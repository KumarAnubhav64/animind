import asyncio

from app.db.repositories import project_repo, scene_repo
from app.services import production_service


def _setup(tmp_path):
    from app.db.session import init_db

    init_db()
    project = project_repo.create(topic="t", audience_level="beginner", subject=None)
    video = tmp_path / "scene0.mp4"
    video.write_bytes(b"0" * 2048)
    first = scene_repo.create(project_id=project.id, idx=0, title="s0", narration="n")
    scene_repo.update(first.id, status="ready", manim_code="x = 1", video_path=str(video))
    second = scene_repo.create(project_id=project.id, idx=1, title="s1", narration="n")
    scene_repo.update(second.id, status="failed", error="visual QA rejected")
    scene_repo.create(project_id=project.id, idx=2, title="s2", narration="n")
    return project


def test_produce_resumes_after_finished_scenes(isolated_storage, monkeypatch):
    project = _setup(isolated_storage)
    produced = []

    async def produce(scene, **kwargs):
        produced.append(scene.idx)
        scene_repo.update(scene.id, status="ready", manim_code="y = 2")
        return True

    async def scenes_for(project_id):
        return sorted(scene_repo.list_for_project(project_id), key=lambda s: s.idx)

    async def restitch(project_id):
        return None

    monkeypatch.setattr(production_service, "produce_scene", produce)
    monkeypatch.setattr(production_service, "_wait_for_storyboard", scenes_for)
    monkeypatch.setattr(production_service, "restitch", restitch)
    asyncio.run(production_service.produce_project(project.id))

    assert produced == [1, 2]
    kept = sorted(scene_repo.list_for_project(project.id), key=lambda s: s.idx)[0]
    assert kept.status == "ready" and kept.manim_code == "x = 1"


def test_missing_video_means_the_scene_is_redone(isolated_storage, monkeypatch):
    project = _setup(isolated_storage)
    (isolated_storage / "scene0.mp4").unlink()
    scenes = scene_repo.list_for_project(project.id)
    assert production_service._resume_index(scenes) == 0
