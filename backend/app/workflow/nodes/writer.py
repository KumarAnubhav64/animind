"""Writer: structures the explanation into an outline."""
from app.agents.studio_graph import write_node
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class WriterNode(NodeType):
    type = "writer"
    label = "Writer"
    category = "Studio"
    scope = "studio"
    legacy_name = "write"
    agent_label = "Writer"
    requires = ("topic",)
    produces = ("outline",)
    params = (
        ParamSpec(name="model", type="str", default=None, label="Model", settings_key="planner_model"),
        ParamSpec(name="system_prompt", type="text", default=None, label="System prompt", prompt_key="writer"),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return await write_node(state)

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        return {}  # outline persistence arrives with the artifact store
