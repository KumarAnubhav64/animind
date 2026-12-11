import asyncio
from types import SimpleNamespace


def _seed(repo_project, repo_scene, pid, status, scene_statuses):
    repo_project.create(id=pid, topic="t", audience_level="beginner", status=status)
    for i, s in enumerate(scene_statuses):
        repo_scene.create(
            id=f"{pid}-{i}", project_id=pid, idx=i, title="t", narration="n", status=s, attempts=1,
            video_path=f"{pid}/scenes/{pid}-{i}/scene_final.mp4" if s == "ready" else None,
        )


def test_reconcile_resets_in_flight_scenes_only(isolated_storage):
    from app.db.repositories import project_repo, scene_repo
    from app.db.session import init_db
    from app.services.production_service import reconcile_ready_projects

    init_db()
    _seed(project_repo, scene_repo, "p1", "drafting", ["ready", "tts", "coding", "pending", "failed"])
    reconcile_ready_projects()
    statuses = [s.status for s in scene_repo.list_for_project("p1")]
    assert statuses == ["ready", "pending", "pending", "pending", "failed"]
    assert scene_repo.get("p1-0").video_path == "p1/scenes/p1-0/scene_final.mp4"


def test_reconcile_fails_stranded_storyboards(isolated_storage):
    from app.db.repositories import project_repo
    from app.db.session import init_db
    from app.services.production_service import reconcile_ready_projects

    init_db()
    project_repo.create(id="p1", topic="t", audience_level="beginner", status="drafting")
    reconcile_ready_projects()
    project = project_repo.get("p1")
    assert project.status == "failed"
    assert "Storyboard" in project.error


def test_reconcile_sweeps_temp_artifacts(isolated_storage):
    from app.db.session import init_db
    from app.services.production_service import reconcile_ready_projects
    from app.storage import media_root

    init_db()
    render_tmp = media_root() / "p1" / "scenes" / "s1" / ".render-abc"
    render_tmp.mkdir(parents=True)
    (render_tmp / "x.mp4").write_bytes(b"x")
    partial = media_root() / "p1" / ".final-123.mp4"
    partial.write_bytes(b"x")
    keep = media_root() / "p1" / "scenes" / "s1" / "scene_final.mp4"
    keep.write_bytes(b"x")

    reconcile_ready_projects()
    assert not render_tmp.exists()
    assert not partial.exists()
    assert keep.exists()


def test_reset_in_flight_is_scoped_to_project(isolated_storage):
    from app.db.repositories import project_repo, scene_repo
    from app.db.session import init_db

    init_db()
    _seed(project_repo, scene_repo, "p1", "producing", ["coding"])
    _seed(project_repo, scene_repo, "p2", "producing", ["coding"])
    assert scene_repo.reset_in_flight("p1") == 1
    assert scene_repo.get("p1-0").status == "pending"
    assert scene_repo.get("p2-0").status == "coding"


def test_storyboard_tasks_are_tracked_and_cancellable(monkeypatch):
    from app.services import storyboard_service

    started = asyncio.Event()

    async def fake_generate(_pid):
        started.set()
        await asyncio.sleep(3600)

    monkeypatch.setattr(storyboard_service, "generate_storyboard", fake_generate)

    async def main():
        task = storyboard_service.start_storyboard("p1")
        await started.wait()
        assert storyboard_service.storyboard_running("p1")
        await storyboard_service.cancel_storyboard("p1")
        assert task.cancelled()
        await asyncio.sleep(0)
        assert not storyboard_service.storyboard_running("p1")

    asyncio.run(main())


def test_produce_fails_fast_when_storyboard_failed(monkeypatch):
    from app.services import production_service

    project = SimpleNamespace(status="failed", error="Writer crashed")
    updates = []
    monkeypatch.setattr(production_service.project_repo, "get", lambda _pid: project)
    monkeypatch.setattr(production_service.project_repo, "update", lambda _pid, **f: updates.append(f))
    monkeypatch.setattr(production_service.scene_repo, "list_for_project", lambda _pid: [])
    monkeypatch.setattr(production_service, "_discard_final", lambda _pid: None)
    events = []

    async def fake_publish(_pid, event):
        events.append(event)

    monkeypatch.setattr(production_service, "publish", fake_publish)

    async def no_wait(_pid, timeout_s=240.0):
        raise AssertionError("must not wait for a storyboard that already failed")

    monkeypatch.setattr(production_service, "_wait_for_storyboard", no_wait)

    asyncio.run(production_service.produce_project("p1"))
    assert all(u.get("status") != "producing" for u in updates)
    assert updates[-1]["status"] == "failed"
    assert "Writer crashed" in updates[-1]["error"]
