from __future__ import annotations

from app.agents import scene_graph
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType


@register
class MergeNode(NodeType):
    type = "merge"
    label = "Merge"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "merge"
    agent_label = "Editor"
    requires = ("video_path",)
    produces = ("video_path", "duration_s")
    branches = ("ok", "failed")

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        return await scene_graph.merge_node(state)

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        return "ok" if merged.get("video_path") and merged.get("error") is None else "failed"
