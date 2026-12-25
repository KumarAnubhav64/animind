import asyncio

import pytest
from pydantic import ValidationError

from app.pipeline.layout_checks import Defect
from app.pipeline.layout_patch import LayoutPatch, apply_layout_patch, layout_patch_improves
from app.pipeline.spec_compiler import compile_spec
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes import _layout_patch
from app.workflow.nodes.spec_repair import SpecRepairNode
from app.workflow.types import NodeContext


def _spec():
    return SceneSpecV2.model_validate({
        "title": "Capacitance", "beats": [{
            "description": "Show the equation", "narration_cue": 1, "actions": [
                {"op": "add_equation", "id": "formula", "tex": "C=Q/V", "at": [0, 3], "seconds": 1},
                {"op": "add_text", "id": "units", "text": "Farads", "at": [3, 1]},
                {"op": "add_text", "id": "label", "text": "Capacitance", "at": [-3, 0]},
            ],
        }],
    })


def _defect(oid="formula", *, check="out_of_frame"):
    return Defect(check=check, severity="blocking", object_ids=[oid], beat=0, detail="Geometry defect",
                  suggestion={"id": oid, "at": [0, 1]})


def test_patch_preserves_scene_content_and_incident_fields():
    original = _spec()
    patch = LayoutPatch.model_validate({"edits": [{"id": "formula", "at": [0, 1]}]})
    candidate = apply_layout_patch(original, [_defect()], patch)
    expected = original.model_dump()
    expected["beats"][0]["actions"][0]["at"] = [0, 1]
    assert candidate.model_dump() == expected
    assert original.beats[0].actions[0].at == [0, 3]


def test_invalid_patch_rejects_content_regressions_and_unknown_ids():
    with pytest.raises(ValidationError):
        LayoutPatch.model_validate({"edits": [{"id": "formula", "at": [0, 1], "tex": "C=V/Q"}]})
    with pytest.raises(ValidationError):
        LayoutPatch.model_validate({"edits": [{"id": "formula", "at": [0, float("nan")]}]})
    patch = LayoutPatch.model_validate({"edits": [{"id": "units", "at": [0, 1]}]})
    with pytest.raises(ValueError, match="ineligible"):
        apply_layout_patch(_spec(), [_defect()], patch)


def test_new_blocking_defect_cannot_be_traded_for_old_defects():
    before = [_defect(), _defect("units")]
    assert not layout_patch_improves(before, [_defect(check="coverage")])
    assert layout_patch_improves(before, [_defect()])


@pytest.mark.parametrize("new_defects", [[], [_defect(check="coverage")]])
def test_patch_model_repair_is_verified_through_normal_node(monkeypatch, new_defects):
    async def propose(spec, defects, positions, project_id):
        assert set(positions) == {"formula"}
        return LayoutPatch.model_validate({"edits": [{"id": "formula", "at": [0, 1]}]})

    async def measure(code, candidate, ctx, *, check_unlabelled):
        assert check_unlabelled is True
        assert candidate.beats[0].actions[0].at == [0, 1]
        return new_defects

    monkeypatch.setattr(_layout_patch, "request_layout_patch", propose)
    monkeypatch.setattr(_layout_patch, "_measure", measure)
    spec = _spec()
    code = compile_spec(spec, mode="v2")
    state = {
        "spec_json": spec.dump_clean_json(), "spec_mode": "v2", "code": code,
        "layout_defects": [_defect().model_dump()], "layout_check_unlabelled": True,
    }
    node = SpecRepairNode()
    ctx = NodeContext(graph_node_id="repair", visit=1)
    params = node.resolve_params({"layout_strategy": "patch_model"})
    update = asyncio.run(node.run(state, params, ctx))
    branch = node.choose_branch({**state, **update}, params, ctx)
    if new_defects:
        assert update["layout_patch_result"] == "geometry_rejected"
        assert update.get("code", code) == code
        assert branch == "fallback"
    else:
        assert update["layout_patch_result"] == "accepted"
        assert update["code"] != code
        assert branch == "recheck"


def test_benchmark_evidence_cap_still_verifies_all_blocking_defects(monkeypatch):
    original = [_defect(), _defect("units")]

    async def propose(spec, defects, positions, project_id):
        assert defects == original[:1]
        assert set(positions) == {"formula", "units"}
        return LayoutPatch.model_validate({"edits": [{"id": "formula", "at": [0, 1]}]})

    async def measure(*args, **kwargs):
        return [original[1]]

    monkeypatch.setattr(_layout_patch, "request_layout_patch", propose)
    monkeypatch.setattr(_layout_patch, "_measure", measure)
    result = asyncio.run(_layout_patch.try_layout_patch(
        _spec(), {"layout_defects": [defect.model_dump() for defect in original]},
        NodeContext(graph_node_id="benchmark", visit=1), "v2", "patch_model",
        prompt_defects=original[:1],
    ))
    assert result["layout_patch_result"] == "accepted"
    assert result["layout_patch_metrics"]["after_blocking"] == 1
