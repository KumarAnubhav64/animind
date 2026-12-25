import asyncio
import json

import pytest
from langchain_core.exceptions import OutputParserException

from app.pipeline.spec_compiler import compile_spec
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes import spec_repair
from app.workflow.overrides import prompt_overrides
from app.workflow.registry import get_node_type
from app.workflow.types import NodeContext


@pytest.fixture
def state():
    spec = SceneSpecV2.model_validate({
        "title": "Buoyancy",
        "layout": {"regions": [{"name": "tank", "area": "center", "at": [0, -1]}]},
        "beats": [{"description": "Water and hull", "actions": [
            {"op": "add_shape", "id": "water", "shape": "rect", "width": 5, "height": 2,
             "fill": "blue", "region": "tank"},
            {"op": "add_shape", "id": "hull", "shape": "rect", "width": 2, "height": 1,
             "at": [0, 3], "fill": "grey"},
            {"op": "add_shape", "id": "marker", "shape": "dot", "at": [2, -1]},
            {"op": "label", "id": "hull_label", "target": "hull", "relation": "above", "text": "Hull"},
            {"op": "add_text", "id": "density", "text": "Density", "at": [3, 0]},
        ]}],
    })
    return {
        "project_id": "p",
        "spec_json": spec.dump_clean_json(),
        "code": compile_spec(spec, 9, mode="v2"),
        "spec_mode": "v2",
        "audio_duration": 9,
        "narration": "The hull floats.",
        "visual_description": "Show the labelled hull above the waterline.",
    }


def _with_layout_defect(state):
    return {**state, "layout_defects": [{
        "check": "out_of_frame", "severity": "blocking", "object_ids": ["hull"],
        "beat": 0, "detail": "Hull enters the title band.", "suggestion": {"at": [0, 0.5]},
    }]}


def _stub(monkeypatch, *specs):
    calls = []

    async def call(model, messages, schema, **kwargs):
        if len(calls) == len(specs):
            pytest.fail("unexpected repair planner call")
        reply = specs[len(calls)]
        calls.append((model, messages, schema, kwargs))
        if isinstance(reply, Exception):
            raise reply
        return schema(spec=reply, changes=["Move the hull."], preserve=["water", "density"])

    monkeypatch.setattr(spec_repair, "planner_llm", lambda: "planner")
    monkeypatch.setattr(spec_repair, "structured_call", call)
    return calls


def _run(state, tmp_path=None):
    cls = get_node_type("spec_repair")
    ctx = NodeContext(graph_node_id="repair", visit=1, workdir=tmp_path)
    params = cls.resolve_params({})
    node = cls()
    update = asyncio.run(node.run(state, params, ctx))
    return update, node.choose_branch({**state, **update}, params, ctx)


def test_repair_layout_defects_returns_revised_spec_and_recheck(monkeypatch, state, tmp_path):
    revised = json.loads(state["spec_json"])
    revised["beats"][0]["actions"][1]["at"] = [0, 0.5]
    calls = _stub(monkeypatch, revised)
    state = {**_with_layout_defect(state), "best_spec_json": state["spec_json"], "best_layout_score": 10}
    update, branch = _run(state, tmp_path)

    model, messages, schema, kwargs = calls[0]
    assert model == "planner" and schema is spec_repair.SpecRepair and kwargs["project_id"] == "p"
    human = messages[1][1]
    assert "Hull enters the title band" in human and '"at": [0, 0.5]' in human
    assert "The hull floats." in human and state["visual_description"] in human
    assert update["layout_defects"] == update["qa_failures"] == []
    assert update["spec_path"] is True and update["repair_trigger"] == "layout" and branch == "recheck"
    assert "best_spec_json" not in update and "best_layout_score" not in update
    accepted = SceneSpecV2.model_validate_json(update["spec_json"])
    assert accepted.beats[0].actions[1].at == [0, 0.5]
    assert update["code"] == compile_spec(accepted, 9, mode="v2")

    ctx = NodeContext(graph_node_id="repair", visit=1, workdir=tmp_path)
    artifacts = spec_repair.SpecRepairNode().artifacts(update, ctx)
    assert artifacts == {
        "spec": str(tmp_path / "runs" / "repair-1.spec.json"),
        "code": str(tmp_path / "runs" / "repair-1.py"),
    }
    assert (tmp_path / "runs" / "repair-1.spec.json").read_text() == update["spec_json"]
    assert (tmp_path / "runs" / "repair-1.py").read_text() == update["code"]


def test_repair_vision_failures_uses_qa_failures(monkeypatch, state):
    calls = _stub(monkeypatch, json.loads(state["spec_json"]))
    state.update(error="previous render error", qa_failures=[{
        "item_id": "c1", "text": "The hull is legible.", "object_ids": ["hull_label"],
        "evidence": "The label is obscured.",
    }])
    with prompt_overrides({"spec_repair": "Custom repair prompt"}):
        update, branch = _run(state)
    system, human = calls[0][1]
    assert system == ("system", "Custom repair prompt")
    assert all(text in human[1] for text in ("The hull is legible.", "hull_label", "The label is obscured."))
    assert "previous render error" not in human[1]
    assert update["repair_trigger"] == "vision" and update["qa_failures"] == [] and branch == "recheck"


def test_render_error_second_time_routes_fallback_without_llm(monkeypatch, state):
    calls = _stub(monkeypatch, json.loads(state["spec_json"]))
    state.update(error="Manim rejected the scene.", spec_path=True)
    update, branch = _run(state)
    assert branch == "recheck" and update["render_spec_repairs"] == 1
    assert update["repair_trigger"] == "render" and "Manim rejected the scene." in calls[0][1][1][1]
    update, branch = _run({**state, **update})
    assert branch == "fallback" and update == {"spec_path": False}
    assert len(calls) == 1


def test_repair_rejects_unrequested_deletion(monkeypatch, state):
    revised = json.loads(state["spec_json"])
    revised["beats"][0]["actions"][-2]["id"] = "new_label"
    calls = _stub(monkeypatch, revised)
    update, branch = _run(_with_layout_defect(state))
    assert branch == "recheck" and len(calls) == 1
    assert update["spec_json"] == state["spec_json"] and update["code"] == state["code"]
    assert update["detail"] == "repair rejected: removed hull_label"


def test_repair_allows_deletion_of_named_object(monkeypatch, state):
    revised = json.loads(state["spec_json"])
    revised["beats"][0]["actions"].pop()
    _stub(monkeypatch, revised)
    state["qa_failures"] = [{"object_ids": ["density"], "text": "Remove duplicate density text."}]
    update, branch = _run(state)
    assert branch == "recheck"
    assert json.loads(update["spec_json"]) == revised


def test_invalid_repair_retried_then_kept_current(monkeypatch, state):
    invalid = json.loads(state["spec_json"])
    invalid["beats"][0]["actions"].append({"op": "move", "id": "missing"})
    calls = _stub(monkeypatch, invalid, invalid)
    update, branch = _run(_with_layout_defect(state))
    assert len(calls) == 2 and "'missing' but no object" in calls[1][1][1][1]
    assert update["spec_json"] == state["spec_json"] and update["code"] == state["code"]
    assert branch == "recheck"


def test_schema_failure_retries_with_feedback(monkeypatch, state):
    calls = _stub(monkeypatch, OutputParserException("changes must be an array"), json.loads(state["spec_json"]))
    update, branch = _run(_with_layout_defect(state))
    assert len(calls) == 2 and "changes must be an array" in calls[1][1][1][1]
    assert branch == "recheck" and "detail" not in update


def test_vision_repair_clears_best_layout_lineage(monkeypatch, state, tmp_path):
    """A vision-driven repair must not be thrown away by a later layout gave_up revert."""
    revised = json.loads(state["spec_json"])
    revised["beats"][0]["actions"][0]["fill"] = "teal"
    _stub(monkeypatch, revised)
    state = {**state, "qa_failures": [{"item_id": "c1", "text": "water is blue", "object_ids": ["water"], "evidence": "grey"}],
             "best_spec_json": state["spec_json"], "best_layout_score": 0, "best_layout_defects": []}
    update, branch = _run(state, tmp_path)
    assert branch == "recheck"
    assert update["best_spec_json"] is None
    assert update["best_layout_score"] is None
    assert update["best_layout_defects"] == []


def test_repair_keeps_free_drawing_in_its_own_compile_mode(monkeypatch, state):
    """A v1 (free drawing) scene is recompiled as v1, so repair does not restyle it."""
    state = {**_with_layout_defect(state), "spec_mode": None}
    state["code"] = compile_spec(SceneSpecV2.model_validate_json(state["spec_json"]), 9, mode="v1")

    async def no_change(*args, **kwargs):
        raise ValueError("model unavailable")

    monkeypatch.setattr(spec_repair, "structured_call", no_change)
    monkeypatch.setattr(spec_repair, "planner_llm", lambda: "planner")
    update = asyncio.run(spec_repair.SpecRepairNode().run(state, {}, NodeContext(graph_node_id="spec_repair", visit=1)))
    assert "_tag(" not in update["code"] and update["code"] == state["code"]


def test_layout_rewrite_cannot_change_existing_equation_under_same_id(monkeypatch, state):
    spec = json.loads(state["spec_json"])
    spec["beats"][0]["actions"].append({"op": "add_equation", "id": "formula", "tex": "C=Q/V"})
    state["spec_json"] = json.dumps(spec)
    state["code"] = compile_spec(SceneSpecV2.model_validate(spec), 9, mode="v2")
    changed = json.loads(state["spec_json"])
    changed["beats"][0]["actions"][-1]["tex"] = "C=V/Q"
    calls = _stub(monkeypatch, changed, changed)

    update, branch = _run(_with_layout_defect(state))

    assert branch == "recheck"
    assert "must preserve the existing" in calls[1][1][1][1]
    assert update["spec_json"] == state["spec_json"]
    assert update["code"] == state["code"]
