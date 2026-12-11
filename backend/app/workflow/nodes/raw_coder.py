from __future__ import annotations

from app.agents import scene_graph
from app.workflow.nodes._scene_common import MODEL_PARAM, PROMPT_PARAM, code_artifacts
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType


@register
class RawCoderNode(NodeType):
    type = "raw_coder"
    label = "Raw Coder"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "codegen"
    agent_label = "SceneCoder"
    requires = ("narration",)
    produces = ("code", "attempts")
    params = (MODEL_PARAM("coder_model"), PROMPT_PARAM("coder"))

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return await scene_graph.generate_code(state)

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        return code_artifacts(merged, ctx)
