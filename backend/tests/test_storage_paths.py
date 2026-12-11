import sqlite3
from pathlib import Path

import pytest


def test_to_stored_and_resolve_round_trip(isolated_storage):
    from app.storage import media_root, resolve_stored, to_stored

    file = media_root() / "p1" / "scenes" / "s1" / "scene_final.mp4"
    assert to_stored(file) == "p1/scenes/s1/scene_final.mp4"
    assert resolve_stored("p1/scenes/s1/scene_final.mp4") == file
    assert to_stored(None) is None
    assert resolve_stored(None) is None
    assert resolve_stored("") is None


def test_to_stored_rejects_paths_outside_root(isolated_storage):
    from app.storage import to_stored

    with pytest.raises(ValueError):
        to_stored(isolated_storage / "elsewhere.mp4")


def test_resolve_stored_keeps_legacy_absolute(isolated_storage):
    from app.storage import resolve_stored

    assert resolve_stored("/var/old/final.mp4") == Path("/var/old/final.mp4")


def test_normalize_legacy(tmp_path):
    from app.storage import normalize_legacy

    root = tmp_path / "backend" / "media"
    base = tmp_path / "backend"
    assert normalize_legacy(str(root / "p1" / "final_video.mp4"), root, base) == "p1/final_video.mp4"
    assert normalize_legacy("media/p1/final_video.mp4", root, base) == "p1/final_video.mp4"
    assert normalize_legacy("p1/final_video.mp4", root, base) == "p1/final_video.mp4"
    assert normalize_legacy("/somewhere/else.mp4", root, base) == "/somewhere/else.mp4"


def test_migration_rewrites_legacy_paths(isolated_storage):
    from alembic import command

    from app.config import get_settings
    from app.db.repositories import project_repo, scene_repo
    from app.db.session import alembic_config, get_engine, init_db
    from app.storage import media_root

    # A database at 0002 that still holds absolute paths and a launch-dir-relative path.
    config = alembic_config()
    with get_engine().begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0002_indexes")
    root = media_root()
    raw = sqlite3.connect(Path(get_settings().database_url))
    raw.executescript(f"""
        INSERT INTO projects (id, topic, audience_level, status, final_video_path)
          VALUES ('p1', 't', 'beginner', 'ready', 'media/p1/final_video.mp4');
        INSERT INTO projects (id, topic, audience_level, status, final_video_path)
          VALUES ('p2', 't', 'beginner', 'ready', '{root}/p2/final_video.mp4');
        INSERT INTO scenes (id, project_id, idx, title, narration, status, attempts, video_path, audio_path)
          VALUES ('s1', 'p2', 0, 't', 'n', 'ready', 1, '{root}/p2/scenes/s1/scene_final.mp4', '{root}/p2/scenes/s1/audio.wav');
    """)
    raw.close()

    init_db()

    assert project_repo.get("p2").final_video_path == "p2/final_video.mp4"
    scene = scene_repo.get("s1")
    assert scene.video_path == "p2/scenes/s1/scene_final.mp4"
    assert scene.audio_path == "p2/scenes/s1/audio.wav"
    # 'media/p1/…' resolves against BACKEND_DIR (the old launch dir), which is not this
    # test's media root, so it is outside the root and must be left untouched.
    # (normalize_legacy's own test covers the in-root case.)
    assert project_repo.get("p1").final_video_path == "media/p1/final_video.mp4"


def test_scene_video_endpoint_serves_relative_path(isolated_storage):
    from fastapi.testclient import TestClient

    from app.db.repositories import project_repo, scene_repo
    from app.db.session import init_db
    from app.main import app
    from app.storage import media_root

    init_db()
    video = media_root() / "p1" / "scenes" / "s1" / "scene_final.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"\0" * 2048)
    project_repo.create(id="p1", topic="t", audience_level="beginner", status="drafting")
    scene_repo.create(
        id="s1", project_id="p1", idx=0, title="t", narration="n", status="ready", attempts=1,
        manim_code="x", video_path="p1/scenes/s1/scene_final.mp4",
    )
    with TestClient(app) as client:
        response = client.get("/api/scenes/s1/video")
        assert response.status_code == 200
        assert len(response.content) == 2048
        body = client.get("/api/projects/p1").json()
        assert body["scenes"][0]["video_available"] is True
