"""Phase 3 Task 8: the spec_coder_v2 node, its prompt, and the shared
`generate_spec_with` body that the v1 `generate_spec` still delegates to."""
import asyncio
import json

import pytest

from app.agents import scene_graph
from app.pipeline import spec_compiler
from app.pipeline.events import history
from app.pipeline.spec_compiler import compile_spec, derive_layout
from app.schemas.spec import SceneSpec, SceneSpecV2
from app.workflow.overrides import prompt_overrides
from app.workflow.registry import get_node_type, load_builtin_nodes
from app.workflow.types import NodeContext

load_builtin_nodes()

V1_SPEC = {
    "title": "Spinning arrow",
    "layout": {"regions": [{"name": "circle_area", "area": "left", "at": [-3.4, 0]}]},
    "beats": [
        {"description": "A circle", "actions": [
            {"op": "set_title", "text": "Spinning arrow"},
            {"op": "add_shape", "id": "c", "shape": "circle", "color": "blue", "region": "circle_area"},
            {"op": "add_shape", "id": "d", "shape": "dot", "color": "yellow", "at": [-2.4, 0], "scale": 1.5},
            {"op": "add_equation", "id": "eq", "tex": "e^{i\\omega t}", "at": [3.4, 0], "scale": 1.6},
        ]},
        {"description": "It pulses", "actions": [{"op": "pulse", "target": "c"}, {"op": "wait", "seconds": 1}]},
    ],
}


def _state(project_id: str) -> dict:
    return {
        "scene_id": "s1",
        "project_id": project_id,
        "scene_idx": 0,
        "title": "Why boats float",
        "narration": "A hull pushes water aside and the water pushes back up.",
        "visual_description": "A boat in a tank of water with the buoyant force.",
        "audio_duration": 12.0,
        "context": "",
        "muted": False,
        "recent_specs": "",
    }


def _stub_llm(monkeypatch, result):
    """Stub the spec LLM: capture every structured_call's messages and schema."""
    calls: list[dict] = []

    async def fake_structured(llm, messages, schema, **kwargs):
        calls.append({"llm": llm, "messages": messages, "schema": schema, "kwargs": kwargs})
        return result

    monkeypatch.setattr("app.agents.studio_graph.structured_call", fake_structured)
    monkeypatch.setattr(scene_graph, "spec_llm", lambda: "spec-llm")
    return calls


def _ctx() -> NodeContext:
    return NodeContext(graph_node_id="spec2", visit=1, workdir=None)


# --- v1 stays exactly as before ------------------------------------------------------

def test_v1_generate_spec_unchanged(monkeypatch):
    spec = SceneSpec.model_validate(V1_SPEC)
    calls = _stub_llm(monkeypatch, spec)
    out = asyncio.run(scene_graph.generate_spec(_state("p-v1")))

    from app.prompts.spec_coder import SPEC_CODER_SYSTEM_PROMPT

    (call,) = calls
    assert call["schema"] is SceneSpec
    assert call["llm"] == "spec-llm"
    assert call["kwargs"] == {"project_id": "p-v1"}
    (system, human) = call["messages"]
    assert system == ("system", SPEC_CODER_SYSTEM_PROMPT)
    assert human[0] == "human"
    assert human[1].startswith("Scene title: Why boats float")
    assert human[1].endswith('Return a single JSON object with keys "title" and "beats".')

    expected = derive_layout(spec)
    assert out["code"] == compile_spec(expected, 12.0)
    assert out["spec_json"] == expected.dump_clean_json()
    assert out["status"] == "rendering" and out["attempts"] == 1
    assert "treatment_md" in out and "fell_back" not in out
    events = [e for e in history("p-v1") if e.get("type") == "workflow"]
    assert events and {e["agent"] for e in events} == {"SpecCoder"}
    assert {e["node"] for e in events} == {"specgen"}


def test_v1_generate_spec_honours_prompt_override_and_retries(monkeypatch):
    bad = SceneSpec.model_validate({**V1_SPEC, "layout": None})  # missing layout.regions
    calls = _stub_llm(monkeypatch, bad)
    with prompt_overrides({"spec_coder": "CUSTOM V1"}):
        out = asyncio.run(scene_graph.generate_spec(_state("p-v1-retry")))
    assert len(calls) == 3  # 1 + max_spec_retries
    assert all(c["messages"][0] == ("system", "CUSTOM V1") for c in calls)
    assert "CRITICAL FIXES REQUIRED" not in calls[0]["messages"][1][1]
    assert "CRITICAL FIXES REQUIRED" in calls[1]["messages"][1][1]
    assert out["code"] == compile_spec(derive_layout(bad), 12.0)


def test_v1_generate_spec_falls_back_to_raw_codegen(monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("llm down")

    async def fake_code(state):
        return {"code": "raw", "status": "rendering", "attempts": 1}

    monkeypatch.setattr("app.agents.studio_graph.structured_call", boom)
    monkeypatch.setattr(scene_graph, "spec_llm", lambda: "spec-llm")
    monkeypatch.setattr(scene_graph, "generate_code", fake_code)
    out = asyncio.run(scene_graph.generate_spec(_state("p-v1-fb")))
    assert out["code"] == "raw" and out["fell_back"] is True and out["spec_json"] is None


# --- the v2 node -----------------------------------------------------------------------

def test_spec_coder_v2_node_contract():
    cls = get_node_type("spec_coder_v2")
    v1 = get_node_type("spec_coder")
    assert cls.scope == "scene" and cls.category == "Scene" and cls.kind == "graph"
    assert cls.legacy_name == "specgen" and cls.agent_label == "SpecCoder v2"
    assert cls.requires == v1.requires
    assert set(cls.produces) == set(v1.produces) | {"spec_path"}
    params = {p.name: p for p in cls.params}
    assert params["model"].settings_key == "coder_model"
    assert params["system_prompt"].prompt_key == "spec_coder_v2"


def test_spec_coder_v2_uses_v2_schema_prompt_and_mode(monkeypatch):
    from app.prompts.spec_coder_v2 import SPEC_CODER_V2_EXAMPLES, SPEC_CODER_V2_SYSTEM_PROMPT

    spec = SceneSpecV2.model_validate(json.loads(SPEC_CODER_V2_EXAMPLES[0]["good"]))
    calls = _stub_llm(monkeypatch, spec)
    modes: list[str] = []
    real_compile = spec_compiler.compile_spec

    def spy_compile(parsed, target_duration=None, mode="v1"):
        modes.append(mode)
        return real_compile(parsed, target_duration, mode=mode)

    monkeypatch.setattr(spec_compiler, "compile_spec", spy_compile)
    cls = get_node_type("spec_coder_v2")
    out = asyncio.run(cls().run(_state("p-v2"), cls.resolve_params({}), _ctx()))

    (call,) = calls
    assert call["schema"] is SceneSpecV2
    assert call["messages"][0] == ("system", SPEC_CODER_V2_SYSTEM_PROMPT)
    assert modes == ["v2"]
    assert out["code"] == real_compile(derive_layout(spec), 12.0, mode="v2")
    assert "_tag(" in out["code"]  # v2 compile, not v1
    assert out["spec_json"] == derive_layout(spec).dump_clean_json()
    assert isinstance(SceneSpecV2.model_validate_json(out["spec_json"]), SceneSpecV2)
    events = [e for e in history("p-v2") if e.get("type") == "workflow"]
    assert events and {e["agent"] for e in events} == {"SpecCoder v2"}
    assert {e["node"] for e in events} == {"specgen"}


def test_spec_coder_v2_prompt_override(monkeypatch):
    from app.prompts.spec_coder_v2 import SPEC_CODER_V2_EXAMPLES

    spec = SceneSpecV2.model_validate(json.loads(SPEC_CODER_V2_EXAMPLES[1]["good"]))
    calls = _stub_llm(monkeypatch, spec)
    cls = get_node_type("spec_coder_v2")
    params = cls.resolve_params({"system_prompt": "CUSTOM V2"})
    with prompt_overrides(cls.prompt_map(params)):
        asyncio.run(cls().run(_state("p-v2-ovr"), params, _ctx()))
    assert calls[0]["messages"][0] == ("system", "CUSTOM V2")


def test_spec_coder_v2_sets_spec_path(monkeypatch):
    seen = {}

    async def fake_with(state, schema, system_prompt, mode):
        seen.update(schema=schema, mode=mode)
        return {"code": "c", "spec_json": "{}", "attempts": 1, "status": "rendering"}

    monkeypatch.setattr(scene_graph, "generate_spec_with", fake_with)
    cls = get_node_type("spec_coder_v2")
    out = asyncio.run(cls().run({}, cls.resolve_params({}), _ctx()))
    assert out == {
        "code": "c", "spec_json": "{}", "attempts": 1, "status": "rendering",
        "spec_path": True, "spec_mode": "v2", "best_spec_json": None,
    }
    assert seen == {"schema": SceneSpecV2, "mode": "v2"}


def test_spec_coder_v2_falls_back_with_spec_path(monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("llm down")

    async def fake_code(state):
        return {"code": "raw", "status": "rendering", "attempts": 1}

    monkeypatch.setattr("app.agents.studio_graph.structured_call", boom)
    monkeypatch.setattr(scene_graph, "spec_llm", lambda: "spec-llm")
    monkeypatch.setattr(scene_graph, "generate_code", fake_code)
    cls = get_node_type("spec_coder_v2")
    out = asyncio.run(cls().run(_state("p-v2-fb"), cls.resolve_params({}), _ctx()))
    assert out["code"] == "raw" and out["fell_back"] is True
    assert out["spec_path"] is True and out["best_spec_json"] is None


def test_spec_coder_v2_artifacts(tmp_path):
    n = get_node_type("spec_coder_v2")()
    n.artifacts({"code": "c", "spec_json": "{}"}, NodeContext(graph_node_id="sc", visit=1, workdir=tmp_path))
    assert (tmp_path / "runs" / "sc-1.py").read_text() == "c"
    assert (tmp_path / "runs" / "sc-1.spec.json").read_text() == "{}"


# --- the v2 prompt ---------------------------------------------------------------------

def test_v2_prompt_mentions_rect_fill_connect_relation():
    from app.prompts.spec_coder import SPEC_CODER_SYSTEM_PROMPT
    from app.prompts.spec_coder_v2 import SPEC_CODER_V2_SYSTEM_PROMPT as p

    for needle in ('"rect"', "width", "height", "fill", "fill_opacity", "points",
                   "polyline", "polygon", "add_group", "children", "container",
                   "connect", "from_anchor", "to_anchor", "relation", "inside"):
        assert needle in p, needle
    lowered = p.lower()
    assert "prefer rect" in lowered and "explicit width" in lowered
    assert "every arrow that refers to an object must use connect" in lowered
    assert "labels use relation" in lowered
    # the v1 rules are composed in, not forked; the v1 few-shot is not reused
    rules = SPEC_CODER_SYSTEM_PROMPT.split("FEW-SHOT EXAMPLE")[0]
    assert rules.strip() in p
    assert "The Spinning Arrow" not in p


def test_v2_prompt_examples_parse_and_compile():
    from app.prompts.spec_coder_v2 import SPEC_CODER_V2_EXAMPLES, SPEC_CODER_V2_SYSTEM_PROMPT

    assert len(SPEC_CODER_V2_EXAMPLES) == 2
    for ex in SPEC_CODER_V2_EXAMPLES:
        for kind in ("good", "bad"):
            assert ex[kind] in SPEC_CODER_V2_SYSTEM_PROMPT
            spec = SceneSpecV2.model_validate(json.loads(ex[kind]))
            assert spec.validate_ids() == [], (ex["name"], kind, spec.validate_ids())
            compile_spec(spec, 12.0, mode="v2")


def test_v2_vocabulary_and_example_summaries_survive_prompt_trimming():
    from app.agents.llm import _fit_to_budget, _SPEC_MAX_TOKENS
    from app.prompts.spec_coder_v2 import SPEC_CODER_V2_SYSTEM_PROMPT

    messages = [
        ("system", SPEC_CODER_V2_SYSTEM_PROMPT),
        ("human", "Scene: a hull floating in a tank."),
    ]
    fitted = _fit_to_budget(messages, _SPEC_MAX_TOKENS, max_input_tokens=1500)
    system = fitted[0][1]
    assert "FEW-SHOT EXAMPLES" not in system
    assert "from_anchor: bottom" in system and "relation: inside" in system
    assert fitted[1] == messages[1]


def test_v2_water_tank_example_binds_arrow_to_hull():
    from app.prompts.spec_coder_v2 import SPEC_CODER_V2_EXAMPLES

    spec = SceneSpecV2.model_validate(json.loads(SPEC_CODER_V2_EXAMPLES[0]["good"]))
    actions = {a.id: a for b in spec.beats for a in b.actions if a.id}
    water, hull = actions["water"], actions["hull"]
    assert water.shape == "rect" and water.fill == "blue" and water.width and water.height
    assert hull.shape == "rect" and hull.fill
    # hull sits partly inside the water: overlapping y spans, hull top above the waterline
    tank_region = next(region for region in spec.layout.regions if region.name == water.region)
    w_top = tank_region.at[1] + water.height / 2
    h_bottom, h_top = hull.at[1] - hull.height / 2, hull.at[1] + hull.height / 2
    assert h_bottom < w_top < h_top
    (arrow,) = [a for a in actions.values() if a.op == "connect"]
    assert (arrow.from_id, arrow.from_anchor) == ("hull", "bottom")
    label = actions[arrow.to]
    assert (label.op, label.target, label.relation) == ("label", "hull", "above")
    assert arrow.to_anchor == "bottom" and label.at is None


def test_v2_force_example_uses_relation_labels():
    from app.prompts.spec_coder_v2 import SPEC_CODER_V2_EXAMPLES

    spec = SceneSpecV2.model_validate(json.loads(SPEC_CODER_V2_EXAMPLES[1]["good"]))
    actions = [a for b in spec.beats for a in b.actions]
    labels = [a for a in actions if a.op == "label"]
    assert len(labels) >= 2 and all(a.relation for a in labels)
    connects = [a for a in actions if a.op == "connect"]
    assert connects and all(a.from_anchor and a.to_anchor for a in connects)
    assert not [a for a in actions if a.op == "add_shape" and a.shape == "arrow"]
