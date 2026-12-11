import asyncio

import pytest

from app.pipeline.geometry_probe import probe_scene
from app.pipeline.kits.draft import KitDraft
from app.pipeline.layout_checks import check_layout, relations_from_spec
from app.pipeline.spec_compiler import compile_spec

FORCES = {"body": {"label": "Boat"}, "fluid": "Water", "forces": [
    {"label": "Buoyancy", "direction": "up", "magnitude": 2},
    {"label": "Weight", "direction": "down", "magnitude": 2}]}


def _focus_steps(spec):
    return [(beat_index, a.target) for beat_index, beat in enumerate(spec.beats)
            for a in beat.actions if a.op == "focus"]


def test_focus_zooms_on_its_item_then_returns_to_the_full_view():
    spec = KitDraft(kit="force_diagram", slots=FORCES, focus=["force1"]).to_spec("Floating", 20)
    assert _focus_steps(spec) == [(1, "diagram.force1"), (2, "all")]
    assert not spec.validate_ids()
    code = compile_spec(spec, 20, "v2")
    assert "self.camera.frame.animate.set_width(min(config.frame_width" in code
    assert "self.camera.frame.animate.set_width(config.frame_width).move_to(ORIGIN)" in code


def test_focus_rejects_unknown_items():
    with pytest.raises(ValueError, match="focus items must be kit items"):
        KitDraft(kit="force_diagram", slots=FORCES, focus=["hull"]).to_spec("Floating", 20)


def test_without_focus_the_camera_never_moves():
    spec = KitDraft(kit="force_diagram", slots=FORCES).to_spec("Floating", 20)
    assert _focus_steps(spec) == []
    assert "self.camera.frame" not in compile_spec(spec, 20, "v2")


@pytest.mark.render
def test_focused_diagram_keeps_its_labels_in_frame(tmp_path):
    spec = KitDraft(kit="force_diagram", slots=FORCES, focus=["force1", "force2"]).to_spec("Floating", 20)
    code = compile_spec(spec, 20, "v2")
    probe = asyncio.run(probe_scene(code, tmp_path))
    blocking = [d for d in check_layout(probe, relations_from_spec(spec)) if d.severity == "blocking"]
    assert blocking == []
    assert any(s.camera_frame and s.camera_frame[2] - s.camera_frame[0] < 13 for s in probe.snapshots)


def test_kit_coder_hands_a_scene_to_free_drawing_only_when_allowed(monkeypatch):
    from app.workflow.nodes import spec_coder_kits
    from app.workflow.types import NodeContext

    async def custom_choice(*args, **kwargs):
        return KitDraft(kit="custom", slots={})

    monkeypatch.setattr(spec_coder_kits, "structured_call", custom_choice)
    monkeypatch.setattr(spec_coder_kits, "spec_llm", lambda: None)
    node = spec_coder_kits.SpecCoderKitsNode()
    ctx = NodeContext(graph_node_id="spec_coder_kits", visit=1, project_id="p")
    state = {"title": "Order matters", "narration": "Sort the cards first.", "visual_description": "Cards."}

    allowed = asyncio.run(node.run(state, {"allow_custom": True}, ctx))
    assert allowed["kit_custom"] is True and node.choose_branch(allowed, {}, ctx) == "custom"
    refused = asyncio.run(node.run(state, {"allow_custom": False}, ctx))
    assert refused["spec_failed"] is True and node.choose_branch(refused, {}, ctx) == "failed"
