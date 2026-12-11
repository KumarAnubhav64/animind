"""Director: storyboards the outline."""
from app.agents.studio_graph import direct_node
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class DirectorNode(NodeType):
    type = "director"
    label = "Director"
    category = "Studio"
    scope = "studio"
    legacy_name = "direct"
    agent_label = "Director"
    requires = ("outline",)
    produces = ("storyboard", "issues")
    params = (
        ParamSpec(name="model", type="str", default=None, label="Model", settings_key="planner_model"),
        ParamSpec(name="system_prompt", type="text", default=None, label="System prompt", prompt_key="director"),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return await direct_node(state)
