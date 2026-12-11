from __future__ import annotations

from app.agents import scene_graph
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType


@register
class FailSceneNode(NodeType):
    type = "fail_scene"
    label = "Fail Scene"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "fail"
    agent_label = "Producer"
    produces = ("status",)
    branches = ()

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return scene_graph.fail_node(state)
