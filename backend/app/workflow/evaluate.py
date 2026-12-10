"""Evaluation runner: run a workflow over a topic list, one CSV row per scene.

    uv run python -m app.workflow.evaluate --workflow <path.json | id | default> --topics topics.txt
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from app.pipeline.geometry_probe import ProbeError, probe_scene
from app.pipeline.layout_checks import Relations, check_layout, layout_score, occupancy_grid, relations_from_spec
from app.pipeline.spec_compiler import compile_spec
from app.schemas.spec import SceneSpecV2
from app.storage import project_dir, resolve_stored
from app.db.repositories import node_run_repo, project_repo, scene_repo, workflow_repo
from app.db.session import init_db
from app.services import production_service, storyboard_service
from app.workflow.store import sync_builtin_workflows
from app.workflow.types import Workflow
from app.workflow.validator import validate_workflow

COLUMNS = [
    "topic", "project_id", "scene_idx", "scene_status", "render_visits", "fixer_visits",
    "fallback_visits", "qa_visits", "qa_last_branch", "qa_issues", "seconds_total",
    "seconds_by_node", "final_video", "project_status", "error",
    "scene_pass", "produced_video", "layout_checks", "spec_repairs", "vision_check_fails",
    "final_blocking_defects", "final_warnings", "final_layout_score",
    "safe_kit_visits", "spec_failed", "unlabelled_objects", "occupancy",
]

_V2_ONLY_FIELDS = (
    "width", "height", "fill", "fill_opacity", "points", "children", "container",
    "from_anchor", "to_anchor", "style", "relation", "role",
)


def _upsert_named(name: str, wf: Workflow) -> str:
    graph_json = json.dumps(wf.model_dump(mode="json"), ensure_ascii=False)
    existing = next((w for w in workflow_repo.list() if w.name == name and not w.builtin), None)
    if existing is not None:
        workflow_repo.update(existing.id, description=wf.description, graph_json=graph_json)
        return existing.id
    return workflow_repo.create(
        name=name, description=wf.description, graph_json=graph_json, is_default=False, builtin=False
    ).id


def resolve_workflow(spec: str) -> tuple[Workflow, str]:
    """Resolve `--workflow` into (Workflow, workflow row id). Exits on unknown ids."""
    if spec == "default":
        row = workflow_repo.get_default()
    elif spec.endswith(".json"):
        path = Path(spec)
        if not path.is_file():
            raise SystemExit(f"Workflow file not found: {spec}")
        wf = Workflow.model_validate_json(path.read_text(encoding="utf-8"))
        issues = validate_workflow(wf)
        if issues:
            lines = "\n".join(f"  - [{i.code}] {i.message}" for i in issues)
            raise SystemExit(f"Invalid workflow {path}:\n{lines}")
        wid = _upsert_named(f"eval:{path.stem}", wf)
        return wf, wid
    else:
        row = workflow_repo.get(spec) or workflow_repo.get_builtin(spec)
        if row is None:
            raise SystemExit(f"Unknown workflow id: {spec}")
    return Workflow.model_validate_json(row.graph_json), row.id


def _latest_run_only(runs: list) -> list:
    """Keep only the runs of the scene's latest run_id (all runs if none carry one)."""
    with_id = [r for r in runs if getattr(r, "run_id", None)]
    if not with_id:
        return runs
    latest = max(with_id, key=lambda r: (r.started_at, r.id)).run_id
    return [r for r in with_id if r.run_id == latest]


def _scene_metrics(runs: list) -> dict:
    by_type: dict[str, list] = defaultdict(list)
    seconds: dict[str, float] = defaultdict(float)
    for r in runs:
        by_type[r.node_type].append(r)
        if r.finished_at is not None:
            seconds[r.graph_node_id] += (r.finished_at - r.started_at).total_seconds()
    by_node = {k: round(v, 3) for k, v in seconds.items()}
    qa = sorted(by_type.get("vision_qa", []), key=lambda r: r.visit)
    last_branch, issues = "", ""
    if qa:
        last = qa[-1]
        last_branch = last.branch or ""
        try:
            raw = json.loads(last.summary_json or "{}").get("qa_issues") or []
        except (ValueError, AttributeError):
            raw = []
        issues = " | ".join(str(i) for i in raw)
    latest = _latest_run_only(runs)
    gave_up = any(r.branch == "gave_up" for r in latest)
    spec_failed = any(_spec_failed(r) for r in latest)
    return {
        "_gave_up": gave_up,
        "safe_kit_visits": sum(r.node_type == "safe_kit" for r in latest),
        "spec_failed": str(spec_failed).lower(),
        "layout_checks": sum(1 for r in latest if r.node_type == "layout_check"),
        "spec_repairs": sum(1 for r in latest if r.node_type == "spec_repair"),
        "vision_check_fails": sum(
            1 for r in latest if r.node_type == "vision_checks" and r.branch in ("fail", "gave_up")
        ),
        "render_visits": len(by_type.get("render", [])),
        "fixer_visits": len(by_type.get("fixer", [])),
        "fallback_visits": len(by_type.get("fallback_coder", [])),
        "qa_visits": len(qa),
        "qa_last_branch": last_branch,
        "qa_issues": issues,
        "seconds_total": round(sum(by_node.values()), 3),
        "seconds_by_node": json.dumps(by_node, ensure_ascii=False),
    }


def _spec_failed(run) -> bool:
    if run.node_type == "spec_coder_kits":
        return run.branch == "failed"
    if run.node_type in {"spec_coder", "spec_coder_v2"}:
        try:
            return bool(json.loads(run.summary_json or "{}").get("fell_back"))
        except (AttributeError, ValueError, TypeError):
            return False
    return False


def _has_v2_fields(spec: SceneSpecV2) -> bool:
    for beat in spec.beats:
        for a in beat.actions:
            if a.op in {"add_group", "use_kit", "reveal"} or any(getattr(a, f, None) is not None for f in _V2_ONLY_FIELDS):
                return True
    return False


def _code_and_relations(scene) -> tuple[str, Relations]:
    """The code to probe offline and its relations (design 5.8 item 2)."""
    code = scene.manim_code or ""
    if scene.spec_json:
        try:
            spec = SceneSpecV2.model_validate_json(scene.spec_json)
        except ValueError:
            return code, Relations()
        relations = relations_from_spec(spec)
        if _has_v2_fields(spec) or "def _tag(" in code:  # already compiled with tags: probe what rendered
            return code, relations
        return compile_spec(spec, scene.duration_s, mode="v1_tags"), relations
    return code, Relations()


def _probe_dir(scene) -> Path:
    video = resolve_stored(scene.video_path)
    base = video.parent if video is not None else project_dir(scene.project_id) / f"scene_{scene.idx}"
    return base / "eval-probe"


_BLANK_LAYOUT = {
    "final_blocking_defects": "", "final_warnings": "", "final_layout_score": "",
    "unlabelled_objects": "", "occupancy": "",
}


async def _final_layout(scene) -> tuple[dict, str]:
    if not (scene.manim_code or "").strip() and not scene.spec_json:
        return _BLANK_LAYOUT, ""  # nothing stored to probe
    try:
        code, relations = _code_and_relations(scene)
        probe = await probe_scene(code, _probe_dir(scene))
        measured = check_layout(probe, relations, check_unlabelled=True)
        unlabelled = {d.object_ids[0] for d in measured if d.check == "unlabelled_object"}
        defects = [d for d in measured if d.check != "unlabelled_object"]
    except ProbeError as exc:
        return _BLANK_LAYOUT, f"scene {scene.idx} probe: {exc}"
    except Exception as exc:  # noqa: BLE001 - one bad scene must not abort the CSV
        return _BLANK_LAYOUT, f"scene {scene.idx} probe: {type(exc).__name__}: {exc}"
    blocking = sum(1 for d in defects if d.severity == "blocking")
    return {
        "final_blocking_defects": blocking,
        "final_warnings": len(defects) - blocking,
        "final_layout_score": layout_score(defects),
        "unlabelled_objects": len(unlabelled),
        "occupancy": json.dumps(occupancy_grid(probe.snapshots[-1])) if probe.snapshots else "",
    }, ""


async def _rows_for_project(topic: str, project_id: str, error: str | None) -> list[dict]:
    project = project_repo.get(project_id)
    runs = node_run_repo.list_for_project(project_id)
    proj_error = project.error or error or ""
    base = {
        "topic": topic,
        "project_id": project_id,
        "final_video": project.final_video_path or "",
        "project_status": project.status,
        "error": proj_error,
    }
    scenes = scene_repo.list_for_project(project_id)
    if not scenes:
        m = _scene_metrics([])
        m.pop("_gave_up")
        return [{**base, "scene_idx": "", "scene_status": "", "scene_pass": "false",
                 "produced_video": "false", **m}]
    rows = []
    probe_errors = []
    for sc in scenes:
        m = _scene_metrics([r for r in runs if r.scene_id == sc.id])
        gave_up = m.pop("_gave_up")
        ready = sc.status == "ready"
        final = _BLANK_LAYOUT
        if ready:
            final, perr = await _final_layout(sc)
            if perr:
                probe_errors.append(perr)
        rows.append({
            **base,
            "error": sc.error or proj_error,
            "scene_idx": sc.idx,
            "scene_status": sc.status,
            "scene_pass": "true" if ready and not gave_up else "false",
            "produced_video": "true" if ready else "false",
            **m,
            **final,
        })
    if probe_errors:
        joined = "; ".join(probe_errors)
        for row in rows:
            row["error"] = f"{row['error']}; {joined}" if row["error"] else joined
    return rows


async def evaluate(
    wf: Workflow,
    topics: list[str],
    out: Path,
    audience: str = "beginner",
    workflow_id: str | None = None,
    scene_timeout: float = 900,
) -> Path:
    if not math.isfinite(scene_timeout) or scene_timeout <= 0:
        raise ValueError("Scene timeout must be positive and finite")
    init_db()
    sync_builtin_workflows()
    if workflow_id is None:
        workflow_id = _upsert_named(f"eval:{wf.name}", wf)
    out = Path(out)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        for i, topic in enumerate(topics, 1):
            project_id, error = None, None
            try:
                project = storyboard_service.create_project(topic, audience, None, workflow_id=workflow_id)
                project_id = project.id
                await storyboard_service.generate_storyboard(project_id)
                if scene_repo.list_for_project(project_id):
                    await production_service.produce_project(project_id, scene_timeout=scene_timeout)
            except Exception as exc:  # noqa: BLE001 - keep evaluating remaining topics
                error = f"{type(exc).__name__}: {exc}"
            if project_id is None:
                rows = [{c: "" for c in COLUMNS} | {"topic": topic, "project_status": "failed", "error": error}]
            else:
                rows = await _rows_for_project(topic, project_id, error)
            writer.writerows(rows)
            f.flush()
            status = rows[0]["project_status"]
            print(f"[{i}/{len(topics)}] {topic!r}: {status}, {len(rows)} row(s)", flush=True)
    return out


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m app.workflow.evaluate", description=__doc__)
    p.add_argument("--workflow", required=True, help='path.json, workflow id, built-in name, or "default"')
    p.add_argument("--topics", required=True, help="text file, one topic per line")
    p.add_argument("--out", default=None, help="CSV output path (default eval-<UTC timestamp>.csv)")
    p.add_argument("--audience", default="beginner")
    p.add_argument("--scene-timeout", type=float, default=900,
                   help="maximum production time in seconds for each scene (default 900)")
    args = p.parse_args(argv)
    if not math.isfinite(args.scene_timeout) or args.scene_timeout <= 0:
        p.error("--scene-timeout must be positive and finite")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    init_db()
    sync_builtin_workflows()
    topics_path = Path(args.topics)
    if not topics_path.is_file():
        raise SystemExit(f"Topics file not found: {args.topics}")
    topics = [t.strip() for t in topics_path.read_text(encoding="utf-8").splitlines() if t.strip()]
    wf, wid = resolve_workflow(args.workflow)
    out = Path(args.out) if args.out else Path(f"eval-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.csv")
    result = asyncio.run(evaluate(wf, topics, out, args.audience, workflow_id=wid,
                                 scene_timeout=args.scene_timeout))
    print(f"Wrote {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
