import json
from datetime import datetime, timezone

from sqlalchemy import inspect


def test_migration_0004_creates_tables_and_columns(isolated_storage):
    from app.db.session import get_engine, init_db

    init_db()
    insp = inspect(get_engine())
    assert {"workflows", "node_runs"} <= set(insp.get_table_names())
    assert {"id", "name", "description", "graph_json", "is_default", "builtin", "builtin_version",
            "created_at", "updated_at"} <= {c["name"] for c in insp.get_columns("workflows")}
    assert {"workflow_id", "workflow_snapshot", "outline_json"} <= {c["name"] for c in insp.get_columns("projects")}
    assert {"id", "project_id", "scene_id", "graph_node_id", "node_type", "visit", "status", "branch",
            "started_at", "finished_at", "summary_json", "artifacts_json"} <= {
        c["name"] for c in insp.get_columns("node_runs")}
    idx = {i["name"] for i in insp.get_indexes("node_runs")}
    assert {"ix_node_runs_project_id", "ix_node_runs_scene_id"} <= idx


def test_default_workflow_file_is_valid():
    from app.workflow.store import load_default_workflow
    from app.workflow.validator import validate_workflow

    wf = load_default_workflow()
    assert wf.version == 1
    assert validate_workflow(wf) == []
    assert {n.id for n in wf.nodes} >= {"topic_input", "render", "for_each_scene", "stitch"}
    assert wf.node("render").parent == "for_each_scene"


def test_sync_inserts_then_upgrades_on_higher_version(isolated_storage, monkeypatch):
    from app.db.repositories import workflow_repo
    from app.db.session import init_db
    from app.workflow import store

    init_db()
    row = store.sync_builtin_default()
    assert row.builtin and row.is_default and row.builtin_version == 1
    assert store.sync_builtin_default().id == row.id
    assert len(workflow_repo.list()) == 1

    wf = store.load_default_workflow()
    bumped = wf.model_copy(update={"version": 2, "description": "v2"})
    monkeypatch.setattr(store, "load_default_workflow", lambda: bumped)
    again = store.sync_builtin_default()
    assert again.id == row.id and again.builtin_version == 2
    assert json.loads(again.graph_json)["description"] == "v2"
    assert len(workflow_repo.list()) == 1


def test_sync_does_not_steal_default_flag(isolated_storage):
    from app.db.repositories import workflow_repo
    from app.db.session import init_db
    from app.workflow import store

    init_db()
    mine = workflow_repo.create(name="mine", description="", graph_json="{}", is_default=True, builtin=False)
    row = store.sync_builtin_default()
    assert not row.is_default
    assert workflow_repo.get_default().id == mine.id


def test_snapshot_for_legacy_project_is_builtin_default(isolated_storage):
    from app.db.repositories import project_repo
    from app.db.session import init_db
    from app.workflow import store

    init_db()
    legacy = project_repo.create(topic="t")
    assert legacy.workflow_snapshot is None
    wf = store.snapshot_for(legacy)
    assert wf.name == store.load_default_workflow().name

    custom = store.load_default_workflow().model_copy(update={"name": "custom"})
    p = project_repo.create(topic="t", workflow_snapshot=custom.model_dump_json())
    assert store.snapshot_for(p).name == "custom"


def test_node_run_start_finish_roundtrip(isolated_storage):
    from app.db.repositories import node_run_repo, project_repo
    from app.db.session import init_db
    from app.workflow.types import NodeRunRecord

    init_db()
    project = project_repo.create(topic="t")
    t0 = datetime.now(timezone.utc).replace(tzinfo=None)
    rec = NodeRunRecord(project_id=project.id, scene_id="s1", graph_node_id="render", node_type="render",
                        visit=1, status="running", started_at=t0)
    run_id = node_run_repo.start(rec)
    rows = node_run_repo.list_for_project(project.id)
    assert len(rows) == 1 and rows[0].id == run_id and rows[0].status == "running"
    done = rec.model_copy(update={"status": "done", "branch": "ok", "finished_at": datetime.now(timezone.utc).replace(tzinfo=None),
                                  "summary": {"note": "héllo"}, "artifacts": {"video": "a.mp4"}})
    node_run_repo.finish(run_id, done)
    row = node_run_repo.list_for_project(project.id)[0]
    assert (row.status, row.branch) == ("done", "ok")
    assert row.finished_at is not None
    assert json.loads(row.summary_json) == {"note": "héllo"}
    assert "héllo" in row.summary_json
    assert json.loads(row.artifacts_json) == {"video": "a.mp4"}


def test_startup_closes_running_node_runs(isolated_storage):
    from app.db.repositories import node_run_repo, project_repo, workflow_repo
    from app.db.session import init_db
    from app.main import startup
    from app.workflow.types import NodeRunRecord

    init_db()
    project = project_repo.create(topic="t")
    t0 = datetime.now(timezone.utc).replace(tzinfo=None)
    node_run_repo.start(NodeRunRecord(project_id=project.id, graph_node_id="writer", node_type="writer",
                                      visit=1, status="running", started_at=t0))
    node_run_repo.start(NodeRunRecord(project_id=project.id, graph_node_id="researcher", node_type="researcher",
                                      visit=1, status="done", started_at=t0, finished_at=t0))
    startup()
    rows = {r.graph_node_id: r for r in node_run_repo.list_for_project(project.id)}
    assert rows["writer"].status == "failed" and rows["writer"].finished_at is not None
    assert json.loads(rows["writer"].summary_json) == {"error": "interrupted"}
    assert rows["researcher"].status == "done"
    assert workflow_repo.get_default().builtin
    assert node_run_repo.close_running("x") == 0
