"""Smart studio: when a kit scene fails, draw it freely once before using bullet points."""
from __future__ import annotations

from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType

# Kit-path leftovers that would mislead the free-drawing nodes.
KIT_LEFTOVERS = {
    "spec_mode": "v1", "fell_back": False, "error": None, "kit_slots_only": False,
    "layout_defects": [], "qa_failures": [], "render_spec_repairs": 0,
    "best_spec_json": None, "best_layout_score": None, "best_layout_defects": [],
    "best_video_path": None, "best_qa_score": None,
}


@register
class FreeDrawingFirstNode(NodeType):
    type = "free_drawing_first"
    label = "Free Drawing First"
    category = "Scene"
    scope = "scene"
    agent_label = "Producer"
    requires = ("narration",)
    produces = ("free_tried",)
    branches = ("free", "safe")

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        if state.get("free_tried") or state.get("safe_kit"):
            return {"free_route": "safe"}
        return {**KIT_LEFTOVERS, "free_tried": True, "free_route": "free",
                "detail": "the kit could not draw this scene; drawing it freely"}

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        return merged.get("free_route") or "safe"
