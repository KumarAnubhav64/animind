import asyncio
from pathlib import Path

import pytest

from app.agents import scene_graph, vision_critic
from app.config import get_settings
from app.workflow.registry import get_node_type, load_builtin_nodes
from app.workflow.types import NodeContext

load_builtin_nodes()


def ctx(visit=1, workdir=None, node_id="n1"):
    return NodeContext(graph_node_id=node_id, visit=visit, workdir=workdir)


def node(t):
    return get_node_type(t)()


@pytest.mark.parametrize(
    "merged,visit,expected",
    [
        ({"error": None}, 1, "ok"),
        ({"error": "x", "spec_path": True}, 5, "gave_up"),
        ({"error": "x", "spec_path": True, "fell_back": False}, 1, "error_spec"),
        # fix_code clears spec_json; the spec path still routes to the fallback coder
        ({"error": "x", "spec_path": True, "spec_json": None}, 1, "error_spec"),
        ({"error": "x", "spec_path": True, "fell_back": True}, 1, "error"),
        ({"error": "x", "spec_json": "{}"}, 1, "error"),
        ({"error": "x", "spec_json": None}, 1, "error"),
    ],
)
def test_render_branches(merged, visit, expected):
    n = node("render")
    params = n.resolve_params({})
    assert n.choose_branch(merged, params, ctx(visit)) == expected


def test_render_loop_limits_reference_params():
    cls = get_node_type("render")
    assert cls.loop_limits == {"error": "max_attempts", "error_spec": "max_attempts"}
    assert cls.resolve_params({"max_attempts": 99})["max_attempts"] == 10


@pytest.mark.parametrize(
    "merged,expected",
    [
        ({"video_path": "a.mp4", "error": None}, "ok"),
        ({"video_path": None, "error": None}, "failed"),
        ({"video_path": "a.mp4", "error": "boom"}, "failed"),
    ],
)
def test_merge_branches(merged, expected):
    n = node("merge")
    assert n.choose_branch(merged, {}, ctx()) == expected


@pytest.mark.parametrize(
    "merged,visit,expected",
    [
        ({"error": None}, 1, "pass"),
        ({"error": "bad"}, 1, "reject"),
        ({"error": "bad"}, 3, "gave_up"),
    ],
)
def test_vision_qa_branches(merged, visit, expected):
    n = node("vision_qa")
    params = n.resolve_params({})
    assert n.choose_branch(merged, params, ctx(visit)) == expected


@pytest.mark.parametrize(
    "merged,expected",
    [
        ({"qa_failures": []}, "pass"),
        ({"qa_failures": [{"item_id": "c1"}]}, "fail"),
        # a planned (code-laid-out) diagram is never sent to repair
        ({"qa_failures": [{"item_id": "c1"}], "preset": True}, "gave_up"),
    ],
)
def test_vision_checks_keep_a_planned_diagram(merged, expected):
    n = node("vision_checks")
    assert n.choose_branch(merged, n.resolve_params({}), ctx(1)) == expected


def test_vision_qa_skip_takes_pass_branch():
    n = node("vision_qa")
    merged = {"error": None, "qa_warning": "visual QA unavailable"}
    assert n.choose_branch(merged, n.resolve_params({}), ctx(3)) == "pass"


def test_voiceover_disabled_provides_caption_timing(monkeypatch):
    async def boom(state):
        raise AssertionError("must not synth")

    monkeypatch.setattr(scene_graph, "synth_tts", boom)
    n = node("voiceover")
    result = asyncio.run(n.run({"narration": "First idea. Next idea."}, {"enabled": False}, ctx()))
    assert result["audio_path"] is None and result["muted"]
    assert [cue["text"] for cue in result["narration_cues"]] == ["First idea.", "Next idea."]


def test_voiceover_enabled_calls_synth(monkeypatch):
    async def fake(state):
        return {"muted": False}

    monkeypatch.setattr(scene_graph, "synth_tts", fake)
    assert asyncio.run(node("voiceover").run({}, {"enabled": True}, ctx())) == {"muted": False}


def test_spec_coder_model_param_reaches_settings(monkeypatch):
    seen = {}

    async def fake(state):
        seen["model"] = get_settings().coder_model
        return {"attempts": 1}

    monkeypatch.setattr(scene_graph, "generate_spec", fake)
    from app.config import settings_overlay
    from app.workflow.overrides import prompt_overrides

    cls = get_node_type("spec_coder")
    params = cls.resolve_params({"model": "my-model"})
    with settings_overlay(**cls.settings_overrides(params)), prompt_overrides(cls.prompt_map(params)):
        asyncio.run(cls().run({}, params, ctx()))
    assert seen["model"] == "my-model"


def test_fixer_prompt_override_used(monkeypatch):
    captured = {}

    class Response:
        content = (
            "```python\nfrom manim import *\nclass VideoScene(Scene):\n"
            "    def construct(self):\n        self.wait(1)\n```\n"
        )

    async def invoke(_llm, messages, project_id=None):
        captured.setdefault("messages", messages)  # first call is the fixer
        return Response()

    monkeypatch.setattr(scene_graph, "llm_with_retry", invoke)
    state = {
        "attempts": 1, "scene_id": "s1", "title": "t", "narration": "n",
        "visual_description": "v", "code": "x = 1\n", "error": "err", "context": "",
    }
    from app.workflow.overrides import prompt_overrides

    cls = get_node_type("fixer")
    params = cls.resolve_params({"system_prompt": "CUSTOM FIXER"})
    with prompt_overrides(cls.prompt_map(params)):
        result = asyncio.run(cls().run(state, params, ctx()))
    assert result["attempts"] == 2
    assert captured["messages"][0] == ("system", "CUSTOM FIXER")


def test_critique_scene_keeps_frames_when_dir_given(monkeypatch, tmp_path):
    async def fake_extract(video_path, count=3, width=480, out_dir=None):
        d = Path(out_dir)
        d.mkdir(parents=True, exist_ok=True)
        p = d / "f1.jpg"
        p.write_bytes(b"jpg")
        return [p]

    async def fake_critique(llm, content, settings, *, is_router):
        return vision_critic.VisualVerdict(passed=True, issues=[])

    monkeypatch.setattr(vision_critic, "extract_frames", fake_extract)
    monkeypatch.setattr(vision_critic, "_critique_with", fake_critique)
    monkeypatch.setattr(vision_critic, "_vision_llm", lambda: object())
    monkeypatch.setattr(vision_critic, "_router_available", True)
    frames = tmp_path / "frames"
    v = asyncio.run(vision_critic.critique_scene("v.mp4", "n", frames_dir=frames))
    assert v.passed
    assert (frames / "f1.jpg").exists()


def test_vision_qa_run_sets_frames_dir_and_overlay(monkeypatch, tmp_path):
    seen = {}

    async def fake_critique(state):
        s = get_settings()
        seen["dir"] = vision_critic.current_frames_dir.get()
        seen["attempts"] = (s.vision_max_attempts, s.max_scene_retries)
        seen["dir"].mkdir(parents=True)
        return {"error": None}

    monkeypatch.setattr(scene_graph, "critique_node", fake_critique)
    n = node("vision_qa")
    c = ctx(2, tmp_path, "qa")
    asyncio.run(n.run({}, n.resolve_params({}), c))
    assert seen["dir"] == tmp_path / "runs" / "qa-2-frames"
    assert seen["attempts"] == (99, 99)
    assert vision_critic.current_frames_dir.get() is None
    assert n.artifacts({}, c) == {"frames": str(seen["dir"])}
    assert n.artifacts({}, ctx(9, tmp_path, "qa")) == {}


def test_code_artifacts_written_only_with_workdir(tmp_path):
    n = node("fixer")
    merged = {"code": "print(1)"}
    assert n.artifacts(merged, ctx()) == {}
    out = n.artifacts(merged, ctx(2, tmp_path, "fix1"))
    assert Path(out["code"]) == tmp_path / "runs" / "fix1-2.py"
    assert (tmp_path / "runs" / "fix1-2.py").read_text() == "print(1)"


def test_spec_coder_artifacts(tmp_path):
    n = node("spec_coder")
    n.artifacts({"code": "c", "spec_json": "{}"}, ctx(1, tmp_path, "sc"))
    assert (tmp_path / "runs" / "sc-1.py").exists()
    assert (tmp_path / "runs" / "sc-1.spec.json").read_text() == "{}"


def test_render_artifacts_copy_video_per_visit(tmp_path):
    n = node("render")
    video = tmp_path / "scene.mp4"
    assert n.artifacts({"video_path": str(video)}, ctx(1, tmp_path, "r")) == {}  # no file yet
    video.write_bytes(b"visit-1")
    assert n.artifacts({"video_path": str(video)}, ctx()) == {}  # no workdir
    out = n.artifacts({"video_path": str(video)}, ctx(1, tmp_path, "r"))
    assert Path(out["video"]) == tmp_path / "runs" / "r-1.mp4"
    video.write_bytes(b"visit-2")  # the next render overwrites the scene video
    n.artifacts({"video_path": str(video)}, ctx(2, tmp_path, "r"))
    assert (tmp_path / "runs" / "r-1.mp4").read_bytes() == b"visit-1"
    assert (tmp_path / "runs" / "r-2.mp4").read_bytes() == b"visit-2"
    assert n.artifacts({"video_path": None}, ctx(3, tmp_path, "r")) == {}


def test_all_scene_types_registered():
    for t in ["voiceover", "spec_coder", "math_check", "raw_coder", "render", "fixer",
              "fallback_coder", "merge", "vision_qa", "accept_scene", "fail_scene"]:
        cls = get_node_type(t)
        assert cls.scope == "scene" and cls.category == "Scene"
    assert get_node_type("accept_scene").branches == ()
    assert get_node_type("render").legacy_name == "render"
