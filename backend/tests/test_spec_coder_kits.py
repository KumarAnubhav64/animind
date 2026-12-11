import asyncio

import pytest
from pydantic import ValidationError

from app.pipeline.kits.draft import KitDraft
from app.pipeline.spec_compiler import compile_spec
from app.prompts.spec_coder_kits import KITS_EXAMPLES, SPEC_CODER_KITS_SYSTEM_PROMPT
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes import spec_coder_kits, spec_repair
from app.workflow.types import NodeContext


PIPELINE_EXAMPLE = next(example for example in KITS_EXAMPLES if example["kit"] == "pipeline")


def test_prompt_catalogue_and_examples():
    assert "key_points" not in SPEC_CODER_KITS_SYSTEM_PROMPT
    assert "envelope" in SPEC_CODER_KITS_SYSTEM_PROMPT
    for example in KITS_EXAMPLES:
        spec = KitDraft.model_validate(example).to_spec("Example", 20)
        assert spec.validate_ids() == []
        assert "_kit_tile" in compile_spec(spec, mode="v2")
        assert {action.op for beat in spec.beats for action in beat.actions} == {
            "use_kit", "reveal", "wait",
        }


def test_model_cannot_supply_free_shapes_or_fallback():
    with pytest.raises(ValidationError):
        KitDraft.model_validate({**PIPELINE_EXAMPLE, "actions": [{"op": "add_shape"}]})
    with pytest.raises(ValueError, match="available diagram kit"):
        KitDraft(kit="key_points", slots={"heading": "Test", "lines": ["Text"]}).to_spec("Test", 10)


def test_unknown_icon_is_dropped_without_losing_the_label():
    draft = KitDraft(kit="pipeline", slots={"steps": [
        {"label": "Boat", "icon": "unsupported-icon"}, {"label": "Displaces water"},
    ]})
    spec = draft.to_spec("Test", 10)
    assert spec.validate_ids() == []
    assert "_kit_tile('Boat', None" in compile_spec(spec, mode="v2")


@pytest.mark.parametrize("response", ["exception", "invalid", "corrected", "valid"])
def test_spec_coder_uses_bounded_compact_json(monkeypatch, response):
    requests = []

    async def structured(*args, **kwargs):
        assert args[2] is KitDraft
        assert kwargs["method"] == "json_mode"
        requests.append(args[1][-1][1])
        if response == "exception":
            raise RuntimeError("provider unavailable")
        if response == "invalid" or (response == "corrected" and len(requests) == 1):
            return KitDraft(kit="key_points", slots={})
        return KitDraft.model_validate(PIPELINE_EXAMPLE)

    monkeypatch.setattr(spec_coder_kits, "structured_call", structured)
    monkeypatch.setattr(spec_coder_kits, "spec_llm", lambda: object())
    node = spec_coder_kits.SpecCoderKitsNode()
    ctx = NodeContext(graph_node_id=node.type, visit=1, project_id="project", scene_id="scene")
    state = {"scene_id": "scene", "project_id": "project", "title": "Test",
             "narration": "A test narration.", "visual_description": ""}
    result = asyncio.run(node.run(state, {}, ctx))
    success = response in {"valid", "corrected"}
    assert node.choose_branch(result, {}, ctx) == ("next" if success else "failed")
    assert result["spec_path"] is success
    assert len(requests) == (2 if response in {"invalid", "corrected"} else 1)
    if response == "corrected":
        assert "Choose an available diagram kit" in requests[1]
    if success:
        assert SceneSpecV2.model_validate_json(result["spec_json"]).validate_ids() == []
        assert result["kit_slots_only"]
    else:
        assert result["code"] is None


def test_kit_repair_uses_the_same_compact_schema(monkeypatch):
    async def structured(_model, messages, schema, **kwargs):
        assert schema is KitDraft
        assert "steps[0].label" in messages[-1][1]
        return KitDraft.model_validate(next(example for example in KITS_EXAMPLES if example["kit"] == "comparison"))

    monkeypatch.setattr(spec_coder_kits, "structured_call", structured)
    monkeypatch.setattr(spec_repair, "planner_llm", lambda: object())
    draft = KitDraft.model_validate(PIPELINE_EXAMPLE)
    state = {"kit_slots_only": True, "title": "Test", "narration": "Explain the difference.",
             "spec_json": draft.to_spec("Test", None).dump_clean_json(),
             "layout_defects": [{"object_ids": ["diagram.step1.label"], "check": "overlap"}]}
    ctx = NodeContext(graph_node_id="spec_repair", visit=1, project_id="project", scene_id="scene")
    result = asyncio.run(spec_repair.SpecRepairNode().run(state, {}, ctx))
    revised = SceneSpecV2.model_validate_json(result["spec_json"])
    assert revised.beats[0].actions[0].kit == "comparison"
