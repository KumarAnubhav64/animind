from __future__ import annotations

import shutil
from pathlib import Path

from app.agents import scene_graph
from app.workflow.nodes._scene_common import runs_dir
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class RenderNode(NodeType):
    type = "render"
    label = "Render"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "render"
    agent_label = "Renderer"
    requires = ("code",)
    produces = ("video_path", "error")
    branches = ("ok", "gave_up", "error_spec", "error")
    loop_limits = {"error": "max_attempts", "error_spec": "max_attempts"}
    params = (ParamSpec(name="max_attempts", type="int", default=5, label="Max attempts", min=1, max=10),)

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        update = await scene_graph.render_node(state)
        if state.get("spec_mode") == "v2":
            # The layout check has already recorded these in its node run.
            # A render or vision failure should repair the fresh evidence.
            update["layout_defects"] = []
        return update

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        if merged.get("error") is None:
            return "ok"
        if ctx.visit >= params.get("max_attempts", 5):
            return "gave_up"
        # Parity with the old after_render: on the spec path, until the fallback
        # coder has run. spec_json alone is not enough, since fix_code clears it.
        if merged.get("spec_path") and not merged.get("fell_back"):
            return "error_spec"
        return "error"

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        """Copy this visit's video to runs/<graph_node_id>-<visit>.mp4: the next
        render overwrites the scene video, so each visit keeps its own copy."""
        v = merged.get("video_path")
        d = runs_dir(ctx) if v and Path(v).is_file() else None
        if d is None:
            return {}
        dest = d / f"{ctx.graph_node_id}-{ctx.visit}.mp4"
        shutil.copyfile(v, dest)
        return {"video": str(dest)}
