import asyncio

import pytest

from app.pipeline.safe_kit import build_safe_kit_spec
from app.pipeline.spec_compiler import compile_spec
from app.workflow.nodes.safe_kit import SafeKitNode
from app.workflow.nodes.spec_repair import SpecRepairNode
from app.workflow.nodes.vision_checks import VisionChecksNode


@pytest.mark.parametrize("narration", ["", "Unpunctuated", "The mail travels to its destination, " + "long " * 20])
def test_safe_kit_content_validates_and_compiles(narration):
    spec = build_safe_kit_spec("Mail delivery", narration, "Show the sender.")
    assert spec.validate_ids() == []
    slots = spec.beats[0].actions[1].slots
    assert 1 <= len(slots["lines"]) <= 3
    assert all(len(line) <= 60 for line in slots["lines"])
    assert slots["icon"] == "envelope"
    assert "_kit_tile" in compile_spec(spec, mode="v2")


def test_safe_kit_has_no_repair_or_second_render_candidate():
    node = SafeKitNode()
    initial = {"title": "Mail", "narration": "A mail server delivers the message.",
               "best_video_path": "/old/candidate"}
    state = {**initial, **asyncio.run(node.run(initial, {}, None))}
    assert node.choose_branch(state, {}, None) == "next"
    assert state["best_video_path"] is None
    assert asyncio.run(SpecRepairNode().run(state, {}, None))["spec_path"] is False
    assert VisionChecksNode().choose_branch({**state, "qa_failures": ["issue"]}, {}, None) == "gave_up"
    assert node.choose_branch({**state, **asyncio.run(node.run(state, {}, None))}, {}, None) == "failed"
