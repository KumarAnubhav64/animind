"""Tests for produce_project's produce-before-storyboard race guard."""

import asyncio
from types import SimpleNamespace

from app.services import production_service


class _SceneRepo:
    def __init__(self, scenes):
        self.scenes = scenes

    def list_for_project(self, _project_id):
        return list(self.scenes)


class _ProjectRepo:
    def __init__(self, project):
        self.project = project
        self.updates = []

    def get(self, _project_id):
        return self.project

    def update(self, _project_id, **fields):
        self.updates.append(fields)
        for k, v in fields.items():
            setattr(self.project, k, v)


def _fake_scene(idx=0, status="pending"):
    return SimpleNamespace(
        id=f"s{idx}", project_id="p1", idx=idx, title="t", narration="n",
        visual_description="d", status=status, manim_code=None, video_path=None,
        audio_path=None, duration_s=None, attempts=0, spec_json=None, error=None,
    )


def _run(coro):
    return asyncio.run(coro)


def test_wait_for_storyboard_returns_once_scenes_appear(monkeypatch):
    """Scenes written by the background storyboard task unlock the wait."""
    state = {"n": 0}

    def list_for_project(_pid):
        state["n"] += 1
        return [_fake_scene()] if state["n"] >= 2 else []

    monkeypatch.setattr(production_service.scene_repo, "list_for_project", list_for_project)
    monkeypatch.setattr(
        production_service.project_repo, "get",
        lambda _pid: SimpleNamespace(status="drafting", error=None),
    )
    published = []

    async def fake_publish(_pid, event):
        published.append(event)

    monkeypatch.setattr(production_service, "publish", fake_publish)
    scenes = _run(production_service._wait_for_storyboard("p1", timeout_s=5))
    assert [s.id for s in scenes] == ["s0"]
    assert any(
        e.get("node") == "wait_storyboard" for e in published if e.get("type") == "workflow"
    )


def test_wait_for_storyboard_raises_when_storyboard_failed(monkeypatch):
    monkeypatch.setattr(production_service.scene_repo, "list_for_project", lambda _pid: [])
    monkeypatch.setattr(
        production_service.project_repo, "get",
        lambda _pid: SimpleNamespace(status="failed", error="Writer exploded"),
    )
    try:
        _run(production_service._wait_for_storyboard("p1", timeout_s=5))
    except RuntimeError as e:
        assert "Writer exploded" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_wait_for_storyboard_times_out(monkeypatch):
    monkeypatch.setattr(production_service.scene_repo, "list_for_project", lambda _pid: [])
    monkeypatch.setattr(
        production_service.project_repo, "get",
        lambda _pid: SimpleNamespace(status="drafting", error=None),
    )
    try:
        _run(production_service._wait_for_storyboard("p1", timeout_s=0.2))
    except RuntimeError as e:
        assert "timed out" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_produce_project_waits_for_scenes_before_producing(monkeypatch):
    """End-to-end race: produce is called with zero scenes, the storyboard
    writes one a moment later, and production then runs over THAT scene
    instead of failing at restitch with an empty scene list."""
    state = {"n": 0, "produced": []}

    def list_for_project(_pid):
        state["n"] += 1
        return [_fake_scene()] if state["n"] >= 2 else []

    monkeypatch.setattr(production_service.scene_repo, "list_for_project", list_for_project)
    project = SimpleNamespace(id="p1", status="drafting", error=None, final_video_path=None)
    monkeypatch.setattr(production_service.project_repo, "get", lambda _pid: project)
    monkeypatch.setattr(production_service.project_repo, "update", lambda _pid, **f: None)

    async def fake_publish(_pid, _event):
        return None

    monkeypatch.setattr(production_service, "publish", fake_publish)
    monkeypatch.setattr(production_service, "_discard_final", lambda _pid: None)
    monkeypatch.setattr(production_service, "_reset_scenes", lambda scenes, from_idx=0: None)

    async def fake_produce_sequential(scenes, start_idx=0):
        state["produced"] = [s.id for s in scenes]
        return {s.idx: True for s in scenes}

    monkeypatch.setattr(production_service, "_produce_sequential", fake_produce_sequential)

    async def fake_restitch(_pid):
        state["restitched"] = True

    monkeypatch.setattr(production_service, "restitch", fake_restitch)

    monkeypatch.setattr(production_service, "get_settings", lambda: SimpleNamespace(sequential_scenes=True))
    _run(production_service.produce_project("p1"))
    assert state["produced"] == ["s0"], "production must run over the storyboard's scenes"
    assert state.get("restitched") is True
    assert project.status != "failed"
