"""Stitch (orchestrated by the services; metadata only)."""
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class StitchNode(NodeType):
    type = "stitch"
    label = "Stitch"
    category = "Output"
    scope = "project"
    kind = "orchestrated"
    legacy_name = "stitch"
    agent_label = "Editor"
    requires = ()
    branches = ()
    params = ()

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        raise NotImplementedError("stitch is orchestrated by the project services")
