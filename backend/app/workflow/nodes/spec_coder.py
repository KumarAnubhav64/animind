from __future__ import annotations

from app.agents import scene_graph
from app.workflow.nodes._directed_equations import compile_directed_equations
from app.workflow.nodes._scene_common import MODEL_PARAM, PROMPT_PARAM, code_artifacts, write_run_file
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType


@register
class SpecCoderNode(NodeType):
    type = "spec_coder"
    label = "Spec Coder"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "specgen"
    agent_label = "SpecCoder"
    requires = ("narration", "visual_description")
    produces = ("spec_json", "code", "attempts")
    params = (MODEL_PARAM("coder_model"), PROMPT_PARAM("spec_coder"))

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        if directed := await compile_directed_equations(state, ctx):
            return directed
        update = await scene_graph.generate_spec(state)
        return {**update, "spec_path": True}

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        out = code_artifacts(merged, ctx)
        spec = write_run_file(ctx, ".spec.json", merged.get("spec_json"))
        if spec:
            out["spec"] = spec
        return out
