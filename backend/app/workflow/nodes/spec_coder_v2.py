from __future__ import annotations

from app.agents import scene_graph
from app.prompts.spec_coder_v2 import SPEC_CODER_V2_SYSTEM_PROMPT
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes._scene_common import MODEL_PARAM, PROMPT_PARAM
from app.workflow.nodes.spec_coder import SpecCoderNode
from app.workflow.registry import register
from app.workflow.types import NodeContext


@register
class SpecCoderV2Node(SpecCoderNode):
    type = "spec_coder_v2"
    label = "Spec Coder v2"
    agent_label = "SpecCoder v2"
    produces = (*SpecCoderNode.produces, "spec_path")
    params = (MODEL_PARAM("coder_model"), PROMPT_PARAM("spec_coder_v2"))

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        update = await scene_graph.generate_spec_with(
            state, SceneSpecV2, SPEC_CODER_V2_SYSTEM_PROMPT, "v2",
        )
        return {**update, "spec_path": True, "spec_mode": "v2", "best_spec_json": None}
