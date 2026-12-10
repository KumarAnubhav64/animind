"""For Each Scene (orchestrated by the services; metadata only)."""
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class ForEachSceneNode(NodeType):
    type = "for_each_scene"
    label = "For Each Scene"
    category = "Control"
    scope = "project"
    kind = "orchestrated"
    legacy_name = None
    agent_label = "Orchestrator"
    requires = ()
    branches = ("each", "all_ready", "some_failed")
    params = (
        ParamSpec(name="max_scenes", type="int", default=None, label="Max scenes", min=1, max=8, settings_key="max_scenes"),
        ParamSpec(name="stop_on_failure", type="bool", default=True, label="Stop on failure"),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        raise NotImplementedError("for_each_scene is orchestrated by the project services")
