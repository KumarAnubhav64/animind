"""Web research before the Writer plans."""
from app.agents.studio_graph import research_node
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class ResearcherNode(NodeType):
    type = "researcher"
    label = "Researcher"
    category = "Studio"
    scope = "studio"
    legacy_name = "research"
    agent_label = "Researcher"
    requires = ("topic",)
    produces = ("research_brief",)
    params = (
        ParamSpec(name="enabled", type="bool", default=True, label="Enabled", settings_key="research_enabled"),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return await research_node(state)
