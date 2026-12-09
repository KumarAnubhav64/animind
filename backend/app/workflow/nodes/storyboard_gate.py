"""Storyboard Gate (orchestrated by the services; metadata only)."""
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class StoryboardGateNode(NodeType):
    type = "storyboard_gate"
    label = "Storyboard Gate"
    category = "Control"
    scope = "project"
    kind = "orchestrated"
    legacy_name = "storyboard"
    agent_label = "Studio"
    requires = ("storyboard",)
    branches = ("next",)
    params = (ParamSpec(name="auto_continue", type="bool", default=False, label="Auto continue"),)

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        raise NotImplementedError("storyboard_gate is orchestrated by the project services")
