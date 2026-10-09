import pytest
from fastapi.testclient import TestClient


def _scene_dir(root, pid="p1", sid="s1"):
    d = root / pid / "scenes" / sid
    d.mkdir(parents=True)
    return d


def test_prune_keeps_final_audio_and_source(isolated_storage):
    from app.services.media_cleanup import prune_scene_intermediates
    from app.storage import media_root

    d = _scene_dir(media_root())
    for name in ("scene_final.mp4", "scene.mp4", "audio.wav", "scene.py"):
        (d / name).write_bytes(b"x")
    for sub in ("render", "__pycache__", ".render-1"):
        (d / sub).mkdir()
        (d / sub / "f").write_bytes(b"x")
    prune_scene_intermediates(d)
    assert sorted(p.name for p in d.iterdir()) == ["audio.wav", "scene.py", "scene_final.mp4"]


def test_prune_does_nothing_without_final(isolated_storage):
    from app.services.media_cleanup import prune_scene_intermediates
    from app.storage import media_root

    d = _scene_dir(media_root())
    (d / "scene.mp4").write_bytes(b"x")
    prune_scene_intermediates(d)
    assert (d / "scene.mp4").exists()


def test_delete_project_media_refuses_paths_outside_root(isolated_storage):
    from app.services.media_cleanup import delete_project_media

    for bad in ("", ".", "..", "../x", "p1/../..", "/etc"):
        with pytest.raises(ValueError):
            delete_project_media(bad)


def test_delete_endpoint_removes_rows_and_files(isolated_storage):
    from app.db.repositories import message_repo, project_repo, scene_repo
    from app.db.session import init_db
    from app.main import app
    from app.storage import media_root

    init_db()
    with TestClient(app) as client:
        project_repo.create(id="p1", topic="t", audience_level="beginner", status="ready")
        scene_repo.create(id="s1", project_id="p1", idx=0, title="t", narration="n", status="ready", attempts=1)
        message_repo.create(project_id="p1", role="user", content="hi")
        d = _scene_dir(media_root())
        (d / "scene_final.mp4").write_bytes(b"x")

        assert client.delete("/api/projects/p1").status_code == 204
        assert project_repo.get("p1") is None
        assert scene_repo.get("s1") is None
        assert message_repo.list_for_project("p1") == []
        assert not (media_root() / "p1").exists()
        assert client.delete("/api/projects/p1").status_code == 404


def test_delete_endpoint_refuses_busy_project(isolated_storage, monkeypatch):
    from app.db.repositories import project_repo
    from app.db.session import init_db
    from app.main import app
    from app.services import job_manager

    init_db()
    with TestClient(app) as client:
        project_repo.create(id="p1", topic="t", audience_level="beginner", status="producing")
        monkeypatch.setattr(job_manager, "is_busy", lambda pid: pid == "p1")
        assert client.delete("/api/projects/p1").status_code == 409
        assert project_repo.get("p1") is not None
