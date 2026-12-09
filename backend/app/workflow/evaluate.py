"""Evaluation runner: run a workflow over a topic list, one CSV row per scene.

    uv run python -m app.workflow.evaluate --workflow <path.json | id | default> --topics topics.txt
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from app.db.repositories import node_run_repo, project_repo, scene_repo, workflow_repo
from app.db.session import init_db
from app.services import production_service, storyboard_service
from app.workflow.store import sync_builtin_default
from app.workflow.types import Workflow
from app.workflow.validator import validate_workflow

COLUMNS = [
    "topic", "project_id", "scene_idx", "scene_status", "render_visits", "fixer_visits",
    "fallback_visits", "qa_visits", "qa_last_branch", "qa_issues", "seconds_total",
    "seconds_by_node", "final_video", "project_status", "error",
]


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
        row = workflow_repo.get(spec)
        if row is None:
            raise SystemExit(f"Unknown workflow id: {spec}")
    return Workflow.model_validate_json(row.graph_json), row.id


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
    return {
        "render_visits": len(by_type.get("render", [])),
        "fixer_visits": len(by_type.get("fixer", [])),
        "fallback_visits": len(by_type.get("fallback_coder", [])),
        "qa_visits": len(qa),
        "qa_last_branch": last_branch,
        "qa_issues": issues,
        "seconds_total": round(sum(by_node.values()), 3),
        "seconds_by_node": json.dumps(by_node, ensure_ascii=False),
    }


def _rows_for_project(topic: str, project_id: str, error: str | None) -> list[dict]:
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
        return [{**base, "scene_idx": "", "scene_status": "", **_scene_metrics([])}]
    return [
        {
            **base,
            "scene_idx": sc.idx,
            "scene_status": sc.status,
            **_scene_metrics([r for r in runs if r.scene_id == sc.id]),
        }
        for sc in scenes
    ]


async def evaluate(
    wf: Workflow,
    topics: list[str],
    out: Path,
    audience: str = "beginner",
    workflow_id: str | None = None,
) -> Path:
    init_db()
    sync_builtin_default()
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
                    await production_service.produce_project(project_id)
            except Exception as exc:  # noqa: BLE001 - keep evaluating remaining topics
                error = f"{type(exc).__name__}: {exc}"
            if project_id is None:
                rows = [{c: "" for c in COLUMNS} | {"topic": topic, "project_status": "failed", "error": error}]
            else:
                rows = _rows_for_project(topic, project_id, error)
            writer.writerows(rows)
            f.flush()
            status = rows[0]["project_status"]
            print(f"[{i}/{len(topics)}] {topic!r}: {status}, {len(rows)} row(s)", flush=True)
    return out


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m app.workflow.evaluate", description=__doc__)
    p.add_argument("--workflow", required=True, help='path.json, workflow id, or "default"')
    p.add_argument("--topics", required=True, help="text file, one topic per line")
    p.add_argument("--out", default=None, help="CSV output path (default eval-<UTC timestamp>.csv)")
    p.add_argument("--audience", default="beginner")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    init_db()
    sync_builtin_default()
    topics_path = Path(args.topics)
    if not topics_path.is_file():
        raise SystemExit(f"Topics file not found: {args.topics}")
    topics = [t.strip() for t in topics_path.read_text(encoding="utf-8").splitlines() if t.strip()]
    wf, wid = resolve_workflow(args.workflow)
    out = Path(args.out) if args.out else Path(f"eval-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.csv")
    result = asyncio.run(evaluate(wf, topics, out, args.audience, workflow_id=wid))
    print(f"Wrote {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
