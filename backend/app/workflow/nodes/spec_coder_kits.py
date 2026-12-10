"""Generate a compact kit spec, with an explicit safe fallback branch."""
from app.agents import scene_graph
from app.prompts.spec_coder_kits import SPEC_CODER_KITS_SYSTEM_PROMPT
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes._scene_common import MODEL_PARAM, PROMPT_PARAM
from app.workflow.nodes.spec_coder_v2 import SpecCoderV2Node
from app.workflow.registry import register
from app.workflow.types import NodeContext


@register
class SpecCoderKitsNode(SpecCoderV2Node):
    type = "spec_coder_kits"
    label = "Spec Coder (Kits)"
    agent_label = "SpecCoder Kits"
    branches = ("next", "failed")
    params = (MODEL_PARAM("coder_model"), PROMPT_PARAM("spec_coder_kits"))

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        update = await scene_graph.generate_spec_with(
            state, SceneSpecV2, SPEC_CODER_KITS_SYSTEM_PROMPT, "v2",
            prompt_key=self.type, agent_label=self.agent_label, allow_raw_fallback=False,
        )
        return {**update, "spec_path": not update.get("spec_failed"), "spec_mode": "v2",
                "best_spec_json": None}

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        return "failed" if merged.get("spec_failed") else "next"
