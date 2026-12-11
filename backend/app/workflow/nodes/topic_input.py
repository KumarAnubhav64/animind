"""Studio entry node: a no-op that carries the topic into the graph."""
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class TopicInputNode(NodeType):
    type = "topic_input"
    label = "Topic Input"
    category = "Studio"
    scope = "studio"
    legacy_name = "start"
    agent_label = "Studio"

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return {}
