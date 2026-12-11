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


def test_smart_sends_text_only_kits_to_free_drawing(monkeypatch):
    """Equations or bullets alone leave the screen with no picture; Smart draws one instead."""
    from app.workflow.nodes import spec_coder_kits
    from app.workflow.types import NodeContext

    async def equations_choice(*args, **kwargs):
        return KitDraft(kit="equations", slots={"steps": [{"latex": "100 \\times 1.1 = 110"}]})

    monkeypatch.setattr(spec_coder_kits, "structured_call", equations_choice)
    monkeypatch.setattr(spec_coder_kits, "spec_llm", lambda: None)
    node = spec_coder_kits.SpecCoderKitsNode()
    ctx = NodeContext(graph_node_id="spec_coder_kits", visit=1, project_id="p")
    state = {"title": "Year one", "narration": "100 times 1.1 is 110.", "visual_description": "Balance bar grows."}

    smart = asyncio.run(node.run(state, {"allow_custom": True}, ctx))
    assert smart["kit_custom"] is True and node.choose_branch(smart, {}, ctx) == "custom"


SHOTS = [{"terms": ["0.10", "\\times", "100", "=", "10"], "caption": "Year one interest"},
         {"terms": ["110", "\\times", "1.10", "=", "121"], "caption": "Year two balance"}]


def test_equation_shots_are_drawn_beside_the_picture_not_instead_of_it():
    from app.workflow.nodes._directed_equations import brief_with_equations

    state = {"visual_description": "A bar for the balance grows each year.", "equation_shots": SHOTS}
    folded = brief_with_equations(state)
    assert folded["equation_shots"] is None
    assert folded["visual_description"].startswith("A bar for the balance grows each year.")
    assert "1. $0.10 \\times 100 = 10$ (Year one interest)" in folded["visual_description"]
    assert "2. $110 \\times 1.10 = 121$" in folded["visual_description"]
    assert brief_with_equations({"visual_description": "x"}) == {"visual_description": "x"}


def test_smart_draws_a_worked_calculation_freely(monkeypatch):
    from app.workflow.nodes import spec_coder_kits
    from app.workflow.types import NodeContext

    async def must_not_render_equations_only(*args, **kwargs):
        raise AssertionError("Smart must not render an equations-only scene")

    monkeypatch.setattr(spec_coder_kits, "compile_directed_equations", must_not_render_equations_only)
    node = spec_coder_kits.SpecCoderKitsNode()
    ctx = NodeContext(graph_node_id="spec_coder_kits", visit=1, project_id="p")
    state = {"title": "Year two", "narration": "n", "visual_description": "Bars.", "equation_shots": SHOTS}
    out = asyncio.run(node.run(state, {"allow_custom": True}, ctx))
    assert out["kit_custom"] is True and node.choose_branch(out, {}, ctx) == "custom"
