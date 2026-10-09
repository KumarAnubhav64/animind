import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "cleanup_media", Path(__file__).resolve().parents[1] / "scripts" / "cleanup_media.py"
)
cleanup_media = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(cleanup_media)
SceneRef = cleanup_media.SceneRef


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 10)
    return path


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "media"
    files = {
        "orphan_dir": _touch(root / "deadbeef0000" / "final_video.mp4").parent,
        "stray_file": _touch(root / ".reload_test_probe"),
        "partial": _touch(root / "p1" / ".final-1.mp4"),
        "stale_final": _touch(root / "p2" / "final_video.mp4"),
        "good_final": _touch(root / "p1" / "final_video.mp4"),
        "orphan_scene": _touch(root / "p1" / "scenes" / "zz" / "scene_final.mp4").parent,
        "render_tmp": _touch(root / "p1" / "scenes" / "s1" / ".render-a" / "x").parent,
        "legacy_render": _touch(root / "p1" / "scenes" / "s1" / "render" / "x").parent,
        "raw": _touch(root / "p1" / "scenes" / "s1" / "scene.mp4"),
        "good_scene": _touch(root / "p1" / "scenes" / "s1" / "scene_final.mp4"),
        "good_audio": _touch(root / "p1" / "scenes" / "s1" / "audio.wav"),
        "unref_audio": _touch(root / "p1" / "scenes" / "s2" / "audio.wav"),
        "stale_scene": _touch(root / "p1" / "scenes" / "s2" / "scene_final.mp4"),
    }
    projects = {"p1": "ready", "p2": "failed"}
    scenes = {
        "s1": SceneRef("p1", "ready", "p1/scenes/s1/audio.wav"),
        "s2": SceneRef("p1", "failed", None),
    }
    return root, files, projects, scenes


def test_plan_cleanup_classifies_everything(tree):
    root, files, projects, scenes = tree
    planned = {path: reason for path, reason in cleanup_media.plan_cleanup(root, projects, scenes)}
    expected_removed = {
        "orphan_dir", "stray_file", "partial", "stale_final", "orphan_scene",
        "render_tmp", "legacy_render", "raw", "unref_audio", "stale_scene",
    }
    assert set(planned) == {files[k] for k in expected_removed}
    for kept in ("good_final", "good_scene", "good_audio"):
        assert files[kept] not in planned


def test_apply_cleanup_deletes_only_planned(tree):
    root, files, projects, scenes = tree
    items = cleanup_media.plan_cleanup(root, projects, scenes)
    assert cleanup_media.apply_cleanup(items, root) == len(items)
    for kept in ("good_final", "good_scene", "good_audio"):
        assert files[kept].exists()
    assert not files["orphan_dir"].exists()
    assert not files["raw"].exists()


def test_apply_cleanup_refuses_outside_root(tmp_path):
    with pytest.raises(ValueError):
        cleanup_media.apply_cleanup([(tmp_path / "x", "bad")], tmp_path / "media")


def test_safety_refuses_empty_project_set(tree):
    root, files, _projects, _scenes = tree
    items = cleanup_media.plan_cleanup(root, {}, {})
    assert cleanup_media.check_safety(root, {}, {}, items, apply=False)
    assert cleanup_media.check_safety(root, {}, {}, items, apply=True)
    assert files["good_final"].exists()  # nothing was deleted


def test_safety_refuses_plan_that_removes_every_top_level_entry(tmp_path):
    root = tmp_path / "media"
    _touch(root / "deadbeef" / "x")
    _touch(root / "stray")
    projects = {"p1": "ready"}
    items = cleanup_media.plan_cleanup(root, projects, {})
    assert cleanup_media.check_safety(root, projects, {}, items, apply=False)


def test_safety_accepts_normal_plan(tree):
    root, _files, projects, scenes = tree
    items = cleanup_media.plan_cleanup(root, projects, scenes)
    assert cleanup_media.check_safety(root, projects, scenes, items, apply=True) is None


@pytest.mark.parametrize(
    "projects,scene_status",
    [({"p1": "producing"}, "ready"), ({"p1": "stitching"}, "ready"), ({"p1": "ready"}, "rendering"),
     ({"p1": "ready"}, "tts"), ({"p1": "ready"}, "coding"), ({"p1": "ready"}, "merging")],
)
def test_apply_refused_while_render_in_flight(tree, projects, scene_status):
    root, _files, _p, _s = tree
    scenes = {"s1": SceneRef("p1", scene_status, None)}
    items = cleanup_media.plan_cleanup(root, projects, scenes)
    assert cleanup_media.check_safety(root, projects, scenes, items, apply=True)
    assert cleanup_media.check_safety(root, projects, scenes, items, apply=False) is None  # dry run still prints


def test_main_missing_database_aborts_without_creating_or_deleting(tmp_path, monkeypatch):
    from app.config import get_settings
    from app.db import session

    media = tmp_path / "media"
    victim = _touch(media / "something" / "keep.mp4")
    db = tmp_path / "nope.db"
    monkeypatch.setenv("ANIMIND_DATABASE_URL", str(db))
    monkeypatch.setenv("ANIMIND_MEDIA_DIR", str(media))
    get_settings.cache_clear()
    session.reset_engine()
    monkeypatch.setattr("sys.argv", ["cleanup_media.py", "--apply"])
    try:
        assert cleanup_media.main() != 0
    finally:
        session.reset_engine()
        get_settings.cache_clear()
    assert victim.exists()
    assert not db.exists()
