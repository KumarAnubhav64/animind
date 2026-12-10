"""Evaluation runner: CSV rows per scene built from node_runs (no LLM/TTS/Manim)."""
import asyncio
import csv
import json
from datetime import datetime, timedelta

import pytest

COLUMNS = [
    "topic", "project_id", "scene_idx", "scene_status", "render_visits", "fixer_visits",
    "fallback_visits", "qa_visits", "qa_last_branch", "qa_issues", "seconds_total",
    "seconds_by_node", "final_video", "project_status", "error",
    "scene_pass", "produced_video", "layout_checks", "spec_repairs", "vision_check_fails",
    "final_blocking_defects", "final_warnings", "final_layout_score",
    "safe_kit_visits", "spec_failed", "unlabelled_objects", "occupancy",
]


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def fakes(isolated_storage, monkeypatch):
    from app.db.models import NodeRun
    from app.db.repositories import project_repo, scene_repo
    from app.db.session import make_session
    from app.services import production_service, storyboard_service

    def add_run(project_id, scene_id, node_id, node_type, visit, secs, branch=None, summary=None):
        t0 = datetime(2026, 1, 1)
        with make_session() as s:
            s.add(NodeRun(
                project_id=project_id, scene_id=scene_id, graph_node_id=node_id,
                node_type=node_type, visit=visit, status="ok", branch=branch,
                started_at=t0, finished_at=t0 + timedelta(seconds=secs),
                summary_json=json.dumps(summary or {}),
            ))
            s.commit()

    def fake_create_project(topic, audience_level, subject, workflow_id=None):
        return project_repo.create(
            topic=topic, audience_level=audience_level, subject=subject,
            status="drafting", workflow_id=workflow_id,
        )

    async def fake_storyboard(project_id):
        if "boom" in project_repo.get(project_id).topic:
            project_repo.update(project_id, status="failed", error="storyboard exploded")
            return
        for i in range(2):
            scene_repo.create(project_id=project_id, idx=i, title=f"s{i}", narration="n")

    async def fake_produce(project_id, *, scene_timeout):
        s0, s1 = scene_repo.list_for_project(project_id)
        add_run(project_id, s0.id, "render1", "render", 1, 1.5)
        add_run(project_id, s0.id, "render1", "render", 2, 2.0)
        add_run(project_id, s0.id, "fix1", "fixer", 1, 0.25)
        add_run(project_id, s0.id, "qa1", "vision_qa", 1, 1.0, branch="issues",
                summary={"qa_issues": ["bad"]})
        add_run(project_id, s0.id, "qa1", "vision_qa", 2, 1.0, branch="pass",
                summary={"qa_issues": ["overlap", "tiny text"]})
        add_run(project_id, s0.id, "fb", "fallback_coder", 1, 3.0)
        add_run(project_id, None, "stitch", "stitch", 1, 9.0)
        scene_repo.update(s0.id, status="ready")
        scene_repo.update(s1.id, status="failed", error="x")
        project_repo.update(project_id, status="failed", final_video_path=None, error="1 scene failed")

    monkeypatch.setattr(storyboard_service, "create_project", fake_create_project)
    monkeypatch.setattr(storyboard_service, "generate_storyboard", fake_storyboard)
    monkeypatch.setattr(production_service, "produce_project", fake_produce)
    return isolated_storage


def _wf():
    from app.workflow.store import load_default_workflow
    return load_default_workflow()


def test_evaluate_writes_csv_rows_per_scene(fakes):
    from app.workflow.evaluate import evaluate

    out = fakes / "out.csv"
    assert _run(evaluate(_wf(), ["Why boats float"], out)) == out
    with out.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == COLUMNS
        rows = list(reader)
    assert len(rows) == 2
    r0, r1 = rows
    assert r0["topic"] == "Why boats float" and r0["scene_idx"] == "0"
    assert r0["scene_status"] == "ready"
    assert (r0["render_visits"], r0["fixer_visits"], r0["fallback_visits"], r0["qa_visits"]) == ("2", "1", "1", "2")
    assert r0["qa_last_branch"] == "pass"
    assert r0["qa_issues"] == "overlap | tiny text"
    assert json.loads(r0["seconds_by_node"]) == {"render1": 3.5, "fix1": 0.25, "qa1": 2.0, "fb": 3.0}
    assert float(r0["seconds_total"]) == pytest.approx(8.75)
    assert r0["project_status"] == "failed" and r0["error"] == "1 scene failed"
    assert r1["scene_status"] == "failed"
    assert r1["render_visits"] == "0" and r1["qa_last_branch"] == "" and r1["seconds_by_node"] == "{}"


def test_evaluate_continues_after_failed_topic(fakes):
    from app.workflow.evaluate import evaluate

    out = fakes / "out.csv"
    _run(evaluate(_wf(), ["boom topic", "fine topic"], out))
    with out.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    boom = [r for r in rows if r["topic"] == "boom topic"]
    fine = [r for r in rows if r["topic"] == "fine topic"]
    assert len(boom) == 1 and boom[0]["scene_idx"] == ""
    assert boom[0]["project_status"] == "failed" and "storyboard exploded" in boom[0]["error"]
    assert len(fine) == 2


def test_evaluate_passes_workflow_id_to_project(fakes):
    from app.db.repositories import project_repo
    from app.workflow.evaluate import evaluate

    _run(evaluate(_wf(), ["t"], fakes / "o.csv"))
    # evaluate() syncs the default; the project is bound to some workflow id.
    assert project_repo.list()[0].workflow_id


def test_cli_parses_args():
    from app.workflow.evaluate import parse_args

    ns = parse_args(["--workflow", "default", "--topics", "t.txt"])
    assert ns.workflow == "default" and ns.topics == "t.txt"
    assert ns.audience == "beginner" and ns.out is None
    ns = parse_args(["--workflow", "x.json", "--topics", "t.txt", "--out", "o.csv", "--audience", "expert"])
    assert ns.out == "o.csv" and ns.audience == "expert"


def test_resolve_workflow_variants(isolated_storage, tmp_path):
    from app.db.repositories import workflow_repo
    from app.db.session import init_db
    from app.workflow.evaluate import resolve_workflow
    from app.workflow.store import load_default_workflow, sync_builtin_default

    init_db()
    sync_builtin_default()
    wf, wid = resolve_workflow("default")
    assert wid == workflow_repo.get_default().id

    path = tmp_path / "variant.json"
    path.write_text(load_default_workflow().model_dump_json(), encoding="utf-8")
    wf, wid = resolve_workflow(str(path))
    row = workflow_repo.get(wid)
    assert row.name == "eval:variant" and not row.builtin and not row.is_default
    _, wid2 = resolve_workflow(str(path))
    assert wid2 == wid

    assert resolve_workflow(wid)[1] == wid
    with pytest.raises(SystemExit):
        resolve_workflow("nope")


def test_resolve_workflow_rejects_invalid_json_workflow(isolated_storage, tmp_path):
    from app.db.repositories import workflow_repo
    from app.db.session import init_db
    from app.workflow.evaluate import resolve_workflow
    from app.workflow.store import load_default_workflow, sync_builtin_default

    init_db()
    sync_builtin_default()
    wf = load_default_workflow()
    wf.edges = [e for e in wf.edges if e.source != "render"]  # render branches left unconnected
    path = tmp_path / "broken.json"
    path.write_text(wf.model_dump_json(), encoding="utf-8")
    before = len(workflow_repo.list())
    with pytest.raises(SystemExit) as exc:
        resolve_workflow(str(path))
    msg = str(exc.value)
    assert msg.startswith(f"Invalid workflow {path}:")
    assert "render" in msg.lower()
    assert len(workflow_repo.list()) == before  # nothing saved
