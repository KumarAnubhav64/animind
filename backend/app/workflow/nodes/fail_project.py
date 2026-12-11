"""Fail Project (orchestrated by the services; metadata only)."""
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class FailProjectNode(NodeType):
    type = "fail_project"
    label = "Fail Project"
    category = "Output"
    scope = "project"
    kind = "orchestrated"
    legacy_name = "fail_project"
    agent_label = "Producer"
    requires = ()
    branches = ()
    params = ()

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        raise NotImplementedError("fail_project is orchestrated by the project services")
