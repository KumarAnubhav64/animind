from __future__ import annotations

from app.agents import scene_graph
from app.workflow.nodes._scene_common import MODEL_PARAM, PROMPT_PARAM, code_artifacts
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType


@register
class FixerNode(NodeType):
    type = "fixer"
    label = "Fixer"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "fix"
    agent_label = "Fixer"
    requires = ("code", "error")
    produces = ("code", "attempts")
    params = (MODEL_PARAM("fixer_model"), PROMPT_PARAM("fixer"))

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return await scene_graph.fix_code(state)

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        return code_artifacts(merged, ctx)
