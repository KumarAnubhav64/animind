from __future__ import annotations

from app.agents import scene_graph
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class MathCheckNode(NodeType):
    type = "math_check"
    label = "Math Check"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "mathcheck"
    agent_label = "Math Expert"
    requires = ("spec_json",)
    produces = ("spec_json", "code")
    params = (
        ParamSpec(
            name="enabled", type="bool", default=None, label="Enabled", settings_key="math_expert_enabled"
        ),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return await scene_graph.mathcheck(state)
