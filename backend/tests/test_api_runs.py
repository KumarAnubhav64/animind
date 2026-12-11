import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

T0 = datetime(2026, 1, 1, 12, 0, 0)


@pytest.fixture
def client(isolated_storage):
    from app.db.session import init_db
    from app.main import app
    from app.workflow.store import sync_builtin_default

    init_db()
    sync_builtin_default()
    return TestClient(app)


def _run(project_id, scene_id, run_id, node_id, node_type, *, offset=0, secs=2.0, branch=None,
         visit=1, summary=None, artifacts=None, finished=True):
    from app.db.repositories import node_run_repo
    from app.workflow.types import NodeRunRecord

    start = T0 + timedelta(seconds=offset)
    return node_run_repo.start(NodeRunRecord(
        project_id=project_id, scene_id=scene_id, run_id=run_id, graph_node_id=node_id,
        node_type=node_type, visit=visit, status="done" if finished else "running", branch=branch,
        started_at=start, finished_at=start + timedelta(seconds=secs) if finished else None,
        summary=summary or {}, artifacts=artifacts or {},
    ))


def test_project_workflow_with_runs(client):
    from app.db.repositories import project_repo, scene_repo
    from app.workflow.store import snapshot_for

    p = project_repo.create(topic="t")
    s = scene_repo.create(project_id=p.id, idx=3, title="a", narration="n")
    project_repo.update(p.id, workflow_snapshot=snapshot_for(p).model_dump_json())
    _run(p.id, None, "r0", "topic_input", "topic_input", secs=1.26)
    _run(p.id, s.id, "r1", "render", "render", offset=5, artifacts={"video": f"{p.id}/s.mp4"}, finished=False)
    body = client.get(f"/api/projects/{p.id}/workflow").json()
    assert body["workflow"]["nodes"]
    runs = body["runs"]
    assert len(runs) == 2
    studio, scene = runs
    assert studio["scene_id"] is None and studio["scene_idx"] is None
    assert studio["seconds"] == 1.3
    assert scene["scene_idx"] == 3 and scene["seconds"] is None
    assert scene["artifacts"] == {"video": f"/api/artifacts/{p.id}/s.mp4"}
    assert scene["run_id"] == "r1" and scene["summary"] == {}


def test_legacy_project_workflow_empty_runs(client):
    from app.db.repositories import project_repo

    p = project_repo.create(topic="t")
    body = client.get(f"/api/projects/{p.id}/workflow").json()
    assert body["runs"] == []
    assert any(n["id"] == "render" for n in body["workflow"]["nodes"])
    assert client.get("/api/projects/nope/workflow").status_code == 404


def test_artifact_served(client, isolated_storage):
    media = isolated_storage / "media"
    (media / "p1").mkdir()
    (media / "p1" / "a.mp4").write_bytes(b"vid")
    (media / "p1" / "c.py").write_text("print(1)")
    (media / "p1" / "frames").mkdir()
    (media / "p1" / "frames" / "b.png").write_bytes(b"x")
    (media / "p1" / "frames" / "a.png").write_bytes(b"x")
    r = client.get("/api/artifacts/p1/a.mp4")
    assert r.status_code == 200 and r.content == b"vid" and r.headers["content-type"] == "video/mp4"
    r = client.get("/api/artifacts/p1/c.py")
    assert r.headers["content-type"].startswith("text/plain")
    r = client.get("/api/artifacts/p1/frames")
    assert r.json() == {"files": ["/api/artifacts/p1/frames/a.png", "/api/artifacts/p1/frames/b.png"]}
    assert client.get("/api/artifacts/p1/missing.mp4").status_code == 404


def test_artifact_path_traversal_rejected(client, isolated_storage):
    (isolated_storage / "secret.txt").write_text("s")
    assert client.get("/api/artifacts/../secret.txt").status_code == 404
    assert client.get("/api/artifacts/%2e%2e/secret.txt").status_code == 404
    assert client.get("/api/artifacts/p1/..%2f..%2fsecret.txt").status_code == 404
    assert client.get(f"/api/artifacts/%2F{isolated_storage}/secret.txt").status_code == 404
    assert client.get(f"/api/artifacts//{isolated_storage}/secret.txt").status_code == 404


def test_results_aggregates_by_workflow(client):
    from app.db.repositories import project_repo, scene_repo, workflow_repo

    default = workflow_repo.get_default()
    other = workflow_repo.create(name="Other", description="", graph_json="{}", is_default=False, builtin=False)
    empty = workflow_repo.create(name="Empty", description="", graph_json="{}", is_default=False, builtin=False)

    # legacy project (null workflow id) counts under the default workflow
    p1 = project_repo.create(topic="a", status="ready")
    p2 = project_repo.create(topic="b", status="failed", workflow_id=default.id)
    s1 = scene_repo.create(project_id=p1.id, idx=0, title="x", narration="n", status="ready")
    s2 = scene_repo.create(project_id=p2.id, idx=0, title="y", narration="n", status="ready")
    s3 = scene_repo.create(project_id=p2.id, idx=1, title="z", narration="n", status="failed")
    # s1: old run gave up, latest run clean -> passes; 2 renders in latest; blocking 2 then 4 -> last = 4
    _run(p1.id, s1.id, "old", "render", "render", offset=0, branch="gave_up")
    _run(p1.id, s1.id, "new", "render", "render", offset=10, secs=6)
    _run(p1.id, s1.id, "new", "render", "render", offset=20, secs=6, visit=2)
    _run(p1.id, s1.id, "new", "lc", "layout_check", offset=30, summary={"blocking": 2})
    _run(p1.id, s1.id, "new", "lc", "layout_check", offset=40, summary={"blocking": 4}, visit=2)
    _run(p1.id, s1.id, "new", "vc", "vision_checks", offset=50, branch="fail")
    _run(p1.id, s1.id, "new", "vc", "vision_checks", offset=60, branch="pass", visit=2)
    # s2: ready but gave up in latest run -> fails pass
    _run(p2.id, s2.id, "r", "render", "render", offset=0, branch="gave_up")
    _run(p2.id, s2.id, "r", "vc", "vision_checks", offset=5, branch="gave_up")
    # s3 not ready, no runs
    _ = s3
    p3 = project_repo.create(topic="c", status="ready", workflow_id=other.id)
    s4 = scene_repo.create(project_id=p3.id, idx=0, title="w", narration="n", status="ready")
    _run(p3.id, s4.id, "r", "render", "render", secs=30)

    res = {r["workflow_id"]: r for r in client.get("/api/results").json()}
    assert set(res) == {default.id, other.id, empty.id}
    d = res[default.id]
    assert d["name"] == default.name
    assert d["projects"] == 2 and d["scenes"] == 3 and d["videos_made"] == 1
    assert d["scene_pass_rate"] == 0.333
    # mean over 3 scenes: s1 2 renders, s2 1, s3 0
    assert d["mean_takes_per_scene"] == 1.0
    assert d["layout_defects_per_scene"] == 1.333
    assert d["vision_check_fails_per_scene"] == 0.667
    # s1 total secs: 2+6+6+2+2+2+2 = 22; s2: 4 -> 26s / 3 scenes
    assert d["minutes_per_scene"] == round(26 / 60 / 3, 3)
    o = res[other.id]
    assert o["projects"] == 1 and o["scene_pass_rate"] == 1.0 and o["minutes_per_scene"] == 0.5
    z = res[empty.id]
    assert z["projects"] == 0 and z["scenes"] == 0 and z["scene_pass_rate"] == 0
    assert z["mean_takes_per_scene"] == 0 and z["minutes_per_scene"] == 0


def _result(client, name):
    return next(r for r in client.get("/api/results").json() if r["name"] == name)


def test_results_legacy_projects_count_under_builtin_default(client):
    from app.db.repositories import project_repo, workflow_repo

    copy = client.post("/api/workflows", json={"name": "Mine", "duplicate_of": workflow_repo.get_default().id}).json()
    client.put(f"/api/workflows/{copy['id']}/default")
    project_repo.create(topic="legacy")  # no workflow_id
    assert _result(client, "Default")["projects"] == 1
    assert _result(client, "Mine")["projects"] == 0


def test_results_unmeasured_metrics_are_none(client):
    r = _result(client, "Default")
    assert r["layout_defects_per_scene"] is None  # Default has no layout check: not measured, not 0
    assert r["vision_check_fails_per_scene"] == 0.0  # Default does have vision QA
