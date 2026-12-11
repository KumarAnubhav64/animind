from __future__ import annotations

from app.agents import scene_graph
from app.workflow.nodes._scene_common import code_artifacts
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType


@register
class FallbackCoderNode(NodeType):
    type = "fallback_coder"
    label = "Fallback Coder"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "fallback_codegen"
    agent_label = "Fallback Coder"
    requires = ("narration",)
    produces = ("code", "fell_back")

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return await scene_graph.fallback_codegen(state)

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        return code_artifacts(merged, ctx)
