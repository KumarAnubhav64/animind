from __future__ import annotations

from app.agents import scene_graph
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class RenderNode(NodeType):
    type = "render"
    label = "Render"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "render"
    agent_label = "Renderer"
    requires = ("code",)
    produces = ("video_path", "error")
    branches = ("ok", "gave_up", "error_spec", "error")
    loop_limits = {"error": "max_attempts", "error_spec": "max_attempts"}
    params = (ParamSpec(name="max_attempts", type="int", default=5, label="Max attempts", min=1, max=10),)

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return await scene_graph.render_node(state)

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        if merged.get("error") is None:
            return "ok"
        if ctx.visit >= params.get("max_attempts", 5):
            return "gave_up"
        if merged.get("spec_json") and not merged.get("fell_back"):
            return "error_spec"
        return "error"

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        v = merged.get("video_path")
        return {"video": str(v)} if v else {}
