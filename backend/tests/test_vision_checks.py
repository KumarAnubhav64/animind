"""Phase 3 Task 7: spec-grounded vision checks, best-candidate helpers.

The VLM is never called: tests stub the LLM factory functions, `extract_frames`,
or `check_items` itself.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import PIL.Image
import pytest

from app.agents import scene_graph, vision_critic
from app.agents.vision_critic import ChecksVerdict, ItemResult
from app.pipeline.checklist import CheckItem, build_checklist, contact_sheet
from app.schemas.spec import SceneSpecV2
from app.workflow.compiler import RunContext, SceneRunState, compile_scope
from app.workflow.nodes._best import keep_best_layout, keep_best_render, revert_to_best_layout
from app.workflow.registry import get_node_type, load_builtin_nodes
from app.workflow.store import load_default_workflow
from app.workflow.types import NodeContext


@pytest.fixture(autouse=True)
def _reset_vision_flags():
    def reset():
        vision_critic._router_available = True
        vision_critic._router_retry_after = 0.0
        vision_critic._groq_available = True
        vision_critic._groq_retry_after = 0.0

    reset()
    yield
    reset()


# ------------------------------------------------------------------ fixtures

BOAT_SPEC = {
    "title": "Why boats float",
    "beats": [
        {
            "description": "Water and hull",
            "actions": [
                {"op": "add_shape", "id": "water", "shape": "rect", "width": 12, "height": 2,
                 "fill": "blue", "at": [0, -1.5]},
                {"op": "add_shape", "id": "hull", "shape": "triangle", "color": "orange", "at": [0, 0]},
                {"op": "add_shape", "id": "plain_dot", "shape": "dot"},
            ],
        },
        {
            "description": "Buoyancy",
            "actions": [
                {"op": "connect", "id": "buoyancy", "from": "water", "to": "hull", "style": "arrow"},
                {"op": "add_equation", "id": "rho_avg", "tex": r"\rho_{avg} < \rho_{water}", "region": "right"},
                {"op": "add_text", "id": "caption", "text": "Less dense than water", "region": "bottom"},
                {"op": "label", "id": "hull_label", "target": "hull", "text": "hull", "relation": "above"},
            ],
        },
    ],
}

NARRATION = "A boat floats because its average density is lower than water's. That is why steel ships float."
INTENT = "Show a blue water tank with an orange hull on top. An arrow pushes the hull up."


def _spec() -> SceneSpecV2:
    return SceneSpecV2.model_validate(BOAT_SPEC)


def _ctx(visit=1, workdir=None, node_id="vc"):
    return NodeContext(graph_node_id=node_id, visit=visit, workdir=workdir)


def _scene_state(tmp_path: Path, **extra) -> dict:
    video = tmp_path / "scene_final.mp4"
    video.write_bytes(b"fake mp4")
    return {
        "scene_id": "s1",
        "narration": NARRATION,
        "visual_description": INTENT,
        "project_topic": "buoyancy",
        "video_path": str(video),
        "spec_json": _spec().dump_clean_json(),
        **extra,
    }


def _run_node(state: dict, params_raw: dict, ctx: NodeContext) -> tuple[dict, str]:
    load_builtin_nodes()
    cls = get_node_type("vision_checks")
    n = cls()
    params = cls.resolve_params(params_raw)
    update = asyncio.run(n.run(state, params, ctx)) or {}
    merged = {**state, **update}
    return update, n.choose_branch(merged, params, ctx)


def _stub_check_items(monkeypatch, verdict_for):
    """Replace check_items with a stub; `verdict_for(items)` builds the verdict."""
    seen: dict = {}

    async def fake(video_path, items, frames_dir=None):
        seen["video_path"] = video_path
        seen["items"] = items
        seen["frames_dir"] = frames_dir if frames_dir is not None else vision_critic.current_frames_dir.get()
        return verdict_for(items)

    monkeypatch.setattr(vision_critic, "check_items", fake)
    return seen


def _settings(**overrides):
    from app.config import Settings

    base = dict(
        vision_critique=True,
        vision_frame_width=320,
        vision_model_fallback="some-vision-model",
        vision_model_fallback_vision_capable=True,
        groq_api_key="test-key",
        router_api_key="test-key",
    )
    base.update(overrides)
    return Settings(**base)


def _fake_extract_frames(record: dict):
    async def fake(video_path, *, count, width, out_dir=None):
        record["count"] = count
        record["out_dir"] = out_dir
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        paths = []
        for i in range(count):
            p = out / f"frame_{i}.jpg"
            PIL.Image.new("RGB", (width, width * 9 // 16), (20 * i, 40, 80)).save(p, "JPEG")
            paths.append(p)
        return paths

    return fake


class _FakeLLM:
    def __init__(self, reply: str | None = None, exc: Exception | None = None):
        self.reply, self.exc, self.calls = reply, exc, []

    async def ainvoke(self, messages):
        self.calls.append(messages)
        if self.exc is not None:
            raise self.exc

        class _Msg:
            content = self.reply

        return _Msg()


# ------------------------------------------------------------- state keys


def test_scene_run_state_has_phase3_keys():
    keys = SceneRunState.__annotations__
    for k in ("layout_defects", "qa_failures", "best_spec_json", "best_layout_score",
              "best_video_path", "best_qa_score", "render_spec_repairs", "repair_trigger"):
        assert k in keys, k


# ------------------------------------------------------------------ _best.py


def test_keep_best_layout_only_when_strictly_better():
    # first candidate always recorded
    assert keep_best_layout({}, "s1", "code1", 12) == {
        "best_spec_json": "s1", "best_layout_code": "code1", "best_layout_score": 12,
    }
    # a stored spec without a score counts as missing -> worse than anything
    assert keep_best_layout({"best_spec_json": "old"}, "s1", "code1", 50) == {
        "best_spec_json": "s1", "best_layout_code": "code1", "best_layout_score": 50,
    }
    state = {"best_spec_json": "s1", "best_layout_code": "code1", "best_layout_score": 5}
    assert keep_best_layout(state, "s2", "code2", 5) == {}
    assert keep_best_layout(state, "s2", "code2", 7) == {}
    assert keep_best_layout(state, "s2", "code2", 4) == {
        "best_spec_json": "s2", "best_layout_code": "code2", "best_layout_score": 4,
    }
    assert keep_best_layout(state, "s3", "code3", 0) == {
        "best_spec_json": "s3", "best_layout_code": "code3", "best_layout_score": 0,
    }


def test_keep_best_render_only_when_strictly_better():
    assert keep_best_render({}, "a.mp4", 0.5) == {"best_video_path": "a.mp4", "best_qa_score": 0.5}
    assert keep_best_render({"best_video_path": "x.mp4", "best_qa_score": None}, "a.mp4", 1.0) == {
        "best_video_path": "a.mp4", "best_qa_score": 1.0}
    state = {"best_video_path": "a.mp4", "best_qa_score": 0.25}
    assert keep_best_render(state, "b.mp4", 0.25) == {}
    assert keep_best_render(state, "b.mp4", 0.5) == {}
    assert keep_best_render(state, "b.mp4", 0.0) == {"best_video_path": "b.mp4", "best_qa_score": 0.0}


def test_revert_to_best_layout():
    assert revert_to_best_layout({}) == {}
    assert revert_to_best_layout({"best_spec_json": "best spec"}) == {}
    state = {
        "best_spec_json": "best spec", "best_layout_code": "measured code",
        "spec_json": "current spec", "code": "current code",
    }
    assert revert_to_best_layout(state) == {"spec_json": "best spec", "code": "measured code"}


# ------------------------------------------------------------- checklist


def test_build_checklist_items_from_v2_spec():
    items = build_checklist(_spec(), NARRATION, INTENT)
    assert all(isinstance(i, CheckItem) for i in items)
    assert [i.id for i in items] == [f"c{n}" for n in range(1, len(items) + 1)]
    by_obj = {tuple(i.object_ids): i for i in items if i.kind == "spec"}

    water = by_obj[("water",)].text
    assert "`water`" in water and "blue" in water and "filled" in water and "rectangle" in water
    assert "wider than" in water  # 12 x 2
    hull = by_obj[("hull",)].text
    assert "`hull`" in hull and "orange" in hull and "triangle" in hull and "filled" not in hull
    # a default-coloured, unfilled shape has nothing spec-specific to check
    assert ("plain_dot",) not in by_obj

    arrow = by_obj[("buoyancy", "water", "hull")].text
    assert "arrow" in arrow and "`buoyancy`" in arrow and "`water`" in arrow and "`hull`" in arrow
    assert arrow.index("`water`") < arrow.index("`hull`")  # from -> to

    eq = by_obj[("rho_avg",)].text
    assert "equation" in eq and "legible" in eq
    cap = by_obj[("caption",)].text
    assert "Less dense than water" in cap and "legible" in cap
    lbl = by_obj[("hull_label", "hull")].text
    assert '"hull"' in lbl and "`hull`" in lbl

    rel = [i for i in items if i.kind == "relevance"]
    assert [i.text for i in rel] == [
        "The frames visually show: A boat floats because its average density is lower than water's.",
        "The frames visually show: Show a blue water tank with an orange hull on top.",
    ]
    assert all(i.object_ids == [] for i in rel)
    assert items[-2:] == rel  # relevance items come last
    # deterministic
    assert build_checklist(_spec(), NARRATION, INTENT) == items


def test_build_checklist_accepts_v1_spec():
    from app.schemas.spec import SceneSpec

    v1 = SceneSpec.model_validate({
        "title": "t",
        "beats": [{"description": "d", "actions": [
            {"op": "add_shape", "id": "sun", "shape": "circle", "color": "yellow"},
            {"op": "add_equation", "id": "e", "tex": "E=mc^2"},
        ]}],
    })
    items = build_checklist(v1, "", "")
    assert [i.object_ids for i in items] == [["sun"], ["e"]]
    assert "yellow circle" in items[0].text


def test_build_checklist_relevance_only_without_spec():
    items = build_checklist(None, NARRATION, INTENT)
    assert [i.kind for i in items] == ["relevance", "relevance"]
    assert [i.id for i in items] == ["c1", "c2"]
    assert build_checklist(None, "", "") == []
    # identical sentences are not asked twice
    assert len(build_checklist(None, "Same thing.", "Same thing.")) == 1


def test_build_checklist_caps_items_and_relevance():
    many = {
        "title": "many",
        "beats": [{"description": "d", "actions": [
            {"op": "add_shape", "id": f"s{i}", "shape": "circle", "color": "red"} for i in range(20)
        ]}],
    }
    spec = SceneSpecV2.model_validate(many)
    items = build_checklist(spec, NARRATION, INTENT)
    assert len(items) == 12
    assert [i.kind for i in items].count("relevance") == 2
    assert items[-1].kind == "relevance" and items[-2].kind == "relevance"
    assert [i.object_ids[0] for i in items if i.kind == "spec"] == [f"s{i}" for i in range(10)]

    small = build_checklist(spec, NARRATION, INTENT, max_items=3)
    assert [i.kind for i in small] == ["spec", "relevance", "relevance"]
    # relevance never exceeds 2 even with many sentences / no spec
    assert len(build_checklist(None, "One. Two. Three.", "Four. Five.", max_items=12)) == 2


def test_contact_sheet_grid_size(tmp_path):
    frames = []
    for i in range(8):
        p = tmp_path / f"frame_{i}.jpg"
        PIL.Image.new("RGB", (480, 270), (30 * i, 0, 0)).save(p, "JPEG")
        frames.append(p)
    out = contact_sheet(frames, tmp_path / "contact_sheet.jpg")
    assert out == tmp_path / "contact_sheet.jpg" and out.is_file()
    with PIL.Image.open(out) as img:
        assert img.size == (1280, 360)  # 4 cols x 2 rows of 320x180 tiles
    # fewer frames still yields a full-width sheet with the needed rows
    out3 = contact_sheet(frames[:3], tmp_path / "three.jpg")
    with PIL.Image.open(out3) as img:
        assert img.size == (1280, 180)


# ------------------------------------------------------------ check_items


def test_check_items_parses_reply_leniently(monkeypatch, tmp_path):
    items = build_checklist(_spec(), NARRATION, INTENT)
    reply = (
        "<think>the frames show {lots} of stuff</think>\n```json\n"
        + json.dumps({
            "description": "frame 1 shows a blue rectangle",
            "results": [
                {"item_id": "c1", "verdict": "PASS", "evidence": "frame 2: blue filled rectangle"},
                {"item_id": "c2", "verdict": "fail", "evidence": "hull is grey"},
                {"item_id": "c99", "verdict": "fail", "evidence": "unknown id"},
                {"item_id": "c3", "verdict": "maybe", "evidence": "odd verdict"},
            ],
        })
        + "\n```"
    )
    llm = _FakeLLM(reply=reply)
    frames: dict = {}
    monkeypatch.setattr(vision_critic, "get_settings", lambda: _settings())
    monkeypatch.setattr(vision_critic, "_vision_llm", lambda: llm)
    monkeypatch.setattr(vision_critic, "_vision_llm_fallback", lambda: pytest.fail("no fallback needed"))
    monkeypatch.setattr(vision_critic, "extract_frames", _fake_extract_frames(frames))

    verdict = asyncio.run(vision_critic.check_items("v.mp4", items, frames_dir=tmp_path / "f"))
    assert isinstance(verdict, ChecksVerdict) and verdict.skipped_reason is None
    by_id = {r.item_id: r for r in verdict.results}
    assert set(by_id) == {i.id for i in items}  # unknown ids dropped, missing filled
    assert by_id["c1"].verdict == "pass"
    assert by_id["c2"].verdict == "fail" and by_id["c2"].evidence == "hull is grey"
    assert by_id["c3"].verdict == "uncertain"
    assert by_id["c4"].verdict == "uncertain"  # missing from the reply
    assert [r.item_id for r in verdict.results] == [i.id for i in items]  # checklist order

    # 8 frames, one contact sheet in the same dir, one image in one call
    assert frames["count"] == 8
    assert Path(frames["out_dir"]) == tmp_path / "f"
    assert (tmp_path / "f" / "contact_sheet.jpg").is_file()
    assert len(llm.calls) == 1
    human = llm.calls[0][1][1]
    images = [c for c in human if c.get("type") == "image_url"]
    assert len(images) == 1
    text = " ".join(c["text"] for c in human if c.get("type") == "text")
    for i in items:
        assert i.id in text and i.text in text


def test_check_items_uses_contextvar_frames_dir(monkeypatch, tmp_path):
    items = build_checklist(None, NARRATION, "")
    llm = _FakeLLM(reply='{"results": []}')
    frames: dict = {}
    monkeypatch.setattr(vision_critic, "get_settings", lambda: _settings())
    monkeypatch.setattr(vision_critic, "_vision_llm", lambda: llm)
    monkeypatch.setattr(vision_critic, "extract_frames", _fake_extract_frames(frames))
    token = vision_critic.current_frames_dir.set(tmp_path / "ctxdir")
    try:
        verdict = asyncio.run(vision_critic.check_items("v.mp4", items))
    finally:
        vision_critic.current_frames_dir.reset(token)
    assert Path(frames["out_dir"]) == tmp_path / "ctxdir"
    assert (tmp_path / "ctxdir" / "contact_sheet.jpg").is_file()
    assert [r.verdict for r in verdict.results] == ["uncertain"]


def test_check_items_falls_back_to_groq_then_fails_open(monkeypatch, tmp_path):
    items = build_checklist(None, NARRATION, INTENT)
    router = _FakeLLM(exc=RuntimeError("403 insufficient_user_quota"))
    groq = _FakeLLM(reply="not json at all")
    monkeypatch.setattr(vision_critic, "get_settings", lambda: _settings())
    monkeypatch.setattr(vision_critic, "_vision_llm", lambda: router)
    monkeypatch.setattr(vision_critic, "_vision_llm_fallback", lambda: groq)
    monkeypatch.setattr(vision_critic, "extract_frames", _fake_extract_frames({}))

    verdict = asyncio.run(vision_critic.check_items("v.mp4", items, frames_dir=tmp_path))
    assert len(router.calls) == 1 and len(groq.calls) == 1
    assert verdict.results == [] and verdict.skipped_reason
    assert vision_critic._router_available is False  # quota marks the router down

    # router now down: the Groq fallback alone answers
    groq.reply = '{"results": [{"item_id": "c1", "verdict": "fail", "evidence": "e"}]}'
    verdict = asyncio.run(vision_critic.check_items("v.mp4", items, frames_dir=tmp_path))
    assert len(router.calls) == 1 and len(groq.calls) == 2
    assert [r.verdict for r in verdict.results] == ["fail", "uncertain"]


def test_check_items_frame_extraction_failure_fails_open(monkeypatch):
    async def boom(*a, **k):
        raise OSError("no video")

    monkeypatch.setattr(vision_critic, "get_settings", lambda: _settings())
    monkeypatch.setattr(vision_critic, "_vision_llm", lambda: pytest.fail("no call"))
    monkeypatch.setattr(vision_critic, "extract_frames", boom)
    verdict = asyncio.run(vision_critic.check_items("v.mp4", build_checklist(None, NARRATION, "")))
    assert verdict.results == [] and "frame extraction failed" in verdict.skipped_reason


def test_check_items_uses_groq_directly_without_router_key(monkeypatch, tmp_path):
    items = build_checklist(None, NARRATION, "")
    groq = _FakeLLM(reply='{"results": [{"item_id": "c1", "verdict": "pass", "evidence": "frame 2"}]}')
    monkeypatch.setattr(vision_critic, "get_settings", lambda: _settings(router_api_key=None))
    monkeypatch.setattr(vision_critic, "_vision_llm", lambda: pytest.fail("router has no key"))
    monkeypatch.setattr(vision_critic, "_vision_llm_fallback", lambda: groq)
    monkeypatch.setattr(vision_critic, "extract_frames", _fake_extract_frames({}))

    verdict = asyncio.run(vision_critic.check_items("v.mp4", items, frames_dir=tmp_path))

    assert len(groq.calls) == 1
    assert verdict.skipped_reason is None
    assert [result.verdict for result in verdict.results] == ["pass"]


# ---------------------------------------------------------- vision_checks


def test_compiled_workflow_discovers_vision_checks_and_keeps_qa_state(monkeypatch, tmp_path):
    state = _scene_state(tmp_path)

    async def prepare(state):
        return {"code": "stub", "error": None}

    for name in ("synth_tts", "generate_spec", "mathcheck", "render_node", "merge_node"):
        monkeypatch.setattr(scene_graph, name, prepare)
    _stub_check_items(monkeypatch, lambda items: ChecksVerdict(results=[
        ItemResult(item_id=items[0].id, verdict="fail", evidence="The water has no fill.")
    ]))

    workflow = load_default_workflow()
    vision = workflow.node("vision_qa")
    vision.type = "vision_checks"
    vision.params = {"enabled": True, "max_attempts": 1}
    for edge in workflow.out_edges(vision.id):
        if edge.source_branch == "reject":
            edge.source_branch = "fail"
        elif edge.source_branch == "gave_up":
            edge.target = "accept_scene"

    graph = compile_scope(workflow, "scene", RunContext(project_id="boats", workdir=tmp_path))
    result = asyncio.run(graph.ainvoke(state))
    assert result["status"] == "ready"
    assert result["branches"][vision.id] == "gave_up"
    assert result["qa_failures"][0]["object_ids"] == ["water"]
    assert result["qa_warning"]
    assert result["best_video_path"] == result["video_path"] != state["video_path"]
    assert Path(result["video_path"]).read_bytes() == b"fake mp4"


def test_vision_checks_node_contract():
    load_builtin_nodes()
    cls = get_node_type("vision_checks")
    assert cls.scope == "scene" and cls.legacy_name == "critique" and cls.agent_label == "Vision Checker"
    assert cls.requires == ("video_path", "spec_json")
    assert set(cls.produces) == {"qa_failures", "qa_warning", "qa_issues", "best_video_path", "best_qa_score"}
    assert cls.branches == ("pass", "fail", "gave_up")
    assert cls.loop_limits == {"fail": "max_attempts"}
    params = {p.name: p for p in cls.params}
    assert params["enabled"].default is None and params["enabled"].settings_key == "vision_critique"
    assert params["max_attempts"].default == 2
    assert (params["max_attempts"].min, params["max_attempts"].max) == (1, 5)


def test_vision_checks_fail_routes_with_failures(monkeypatch, tmp_path):
    def verdict(items):
        return ChecksVerdict(results=[
            ItemResult(item_id=i.id, verdict="fail" if n == 0 else "pass", evidence=f"ev{n}")
            for n, i in enumerate(items)
        ])

    seen = _stub_check_items(monkeypatch, verdict)
    state = _scene_state(tmp_path)
    update, branch = _run_node(state, {"enabled": True}, _ctx(1, tmp_path))
    assert branch == "fail"
    items = seen["items"]
    assert seen["video_path"] == state["video_path"]
    assert Path(seen["frames_dir"]) == tmp_path / "runs" / "vc-1-frames"
    assert update["qa_failures"] == [{
        "item_id": items[0].id, "text": items[0].text,
        "object_ids": items[0].object_ids, "evidence": "ev0",
    }]
    assert update["qa_issues"] == [items[0].text]
    assert update["best_qa_score"] == pytest.approx(1 / len(items))
    # the merged video is overwritten by the next merge: the best is kept per visit
    best = Path(update["best_video_path"])
    assert best.parent == tmp_path / "runs" and best.read_bytes() == b"fake mp4"
    assert "video_path" not in update


def test_vision_checks_uncertain_does_not_fail(monkeypatch, tmp_path):
    _stub_check_items(monkeypatch, lambda items: ChecksVerdict(results=[
        ItemResult(item_id=i.id, verdict="uncertain", evidence="") for i in items
    ]))
    update, branch = _run_node(_scene_state(tmp_path), {"enabled": True}, _ctx(1, tmp_path))
    assert branch == "pass"
    assert update["qa_failures"] == [] and update["qa_issues"] == []
    assert update["best_qa_score"] == 0.0


def test_vision_checks_gave_up_restores_best_video(monkeypatch, tmp_path):
    _stub_check_items(monkeypatch, lambda items: ChecksVerdict(results=[
        ItemResult(item_id=i.id, verdict="fail", evidence="bad") for i in items
    ]))
    state = _scene_state(tmp_path, best_video_path="/runs/vc-1.mp4", best_qa_score=0.1)
    update, branch = _run_node(state, {"enabled": True}, _ctx(2, tmp_path))
    assert branch == "gave_up"
    assert update["video_path"] == "/runs/vc-1.mp4"
    assert "best_video_path" not in update  # worse candidate never replaces the best
    assert update["qa_failures"] and update["qa_warning"]

    # the current candidate is the best one -> it is what gets kept
    state = _scene_state(tmp_path, best_video_path="/runs/vc-1.mp4", best_qa_score=1.0)
    _stub_check_items(monkeypatch, lambda items: ChecksVerdict(results=[
        ItemResult(item_id=items[0].id, verdict="fail", evidence="bad")
    ]))
    update, branch = _run_node(state, {"enabled": True}, _ctx(2, tmp_path))
    assert branch == "gave_up"
    assert update["video_path"] == update["best_video_path"]
    assert Path(update["video_path"]).parent == tmp_path / "runs"


def test_vision_checks_fail_open_on_outage(monkeypatch, tmp_path):
    """Review focus 5: a VLM outage accepts the scene with a recorded warning."""
    down = _FakeLLM(exc=RuntimeError("503 service unavailable"))
    monkeypatch.setattr(vision_critic, "get_settings", lambda: _settings())
    monkeypatch.setattr(vision_critic, "_vision_llm", lambda: down)
    monkeypatch.setattr(vision_critic, "_vision_llm_fallback", lambda: down)
    monkeypatch.setattr(vision_critic, "extract_frames", _fake_extract_frames({}))
    for visit in (1, 2):  # never fail, never give up
        update, branch = _run_node(_scene_state(tmp_path), {"enabled": True}, _ctx(visit, tmp_path))
        assert branch == "pass"
        assert update["qa_failures"] == [] and update["qa_warning"]
        assert "video_path" not in update
    assert len(down.calls) == 4  # router + fallback, each visit


def test_vision_checks_disabled_takes_pass_branch(monkeypatch, tmp_path):
    _stub_check_items(monkeypatch, lambda items: pytest.fail("must not run when disabled"))
    update, branch = _run_node(_scene_state(tmp_path), {"enabled": False}, _ctx(1, tmp_path))
    assert branch == "pass"
    assert update.get("qa_failures") == []


def test_vision_checks_without_spec_checks_relevance_only(monkeypatch, tmp_path):
    seen = _stub_check_items(monkeypatch, lambda items: ChecksVerdict(results=[]))
    update, branch = _run_node(_scene_state(tmp_path, spec_json=None), {"enabled": True}, _ctx(1, tmp_path))
    assert branch == "pass"
    assert [i.kind for i in seen["items"]] == ["relevance", "relevance"]
