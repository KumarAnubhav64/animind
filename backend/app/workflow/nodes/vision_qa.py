from __future__ import annotations

from pathlib import Path

from app.agents import scene_graph
from app.agents.vision_critic import current_frames_dir
from app.config import settings_overlay
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


def _frames_dir(ctx: NodeContext) -> Path | None:
    if ctx.workdir is None:
        return None
    return Path(ctx.workdir) / "runs" / f"{ctx.graph_node_id}-{ctx.visit}-frames"


@register
class VisionQANode(NodeType):
    type = "vision_qa"
    label = "Vision QA"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "critique"
    agent_label = "Vision Critic"
    requires = ("video_path",)
    produces = ("error", "qa_issues", "qa_warning")
    branches = ("pass", "reject", "gave_up")
    loop_limits = {"reject": "max_attempts"}
    params = (
        ParamSpec(name="enabled", type="bool", default=None, label="Enabled", settings_key="vision_critique"),
        ParamSpec(name="max_attempts", type="int", default=3, label="Max attempts", min=1, max=6),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        frames = _frames_dir(ctx)
        token = current_frames_dir.set(frames)
        try:
            # The router (choose_branch) decides retry/give-up, not critique_node.
            with settings_overlay(vision_max_attempts=99, max_scene_retries=99):
                update = await scene_graph.critique_node(state)
            if update.get("error") and ctx.visit >= params.get("max_attempts", 3):
                # A workflow may accept the last take rather than fail the video;
                # say why on the scene.
                update["qa_warning"] = (f"visual QA still unhappy after {ctx.visit} attempts: "
                                        f"{update['error']}")[:500]
            return update
        finally:
            current_frames_dir.reset(token)

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        if merged.get("error") is None:
            return "pass"
        if ctx.visit >= params.get("max_attempts", 3):
            return "gave_up"
        return "reject"

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        d = _frames_dir(ctx)
        return {"frames": str(d)} if d is not None and d.exists() else {}
