from __future__ import annotations

from app.agents import scene_graph
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType


@register
class AcceptSceneNode(NodeType):
    type = "accept_scene"
    label = "Accept Scene"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "accept"
    agent_label = "Producer"
    requires = ("video_path",)
    produces = ("status",)
    branches = ()

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return scene_graph.accept_node(state)
