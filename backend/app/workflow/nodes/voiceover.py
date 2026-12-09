from __future__ import annotations

from app.agents import scene_graph
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


@register
class VoiceoverNode(NodeType):
    type = "voiceover"
    label = "Voiceover"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "tts"
    agent_label = "Voice Artist"
    requires = ("narration",)
    produces = ("audio_path", "audio_duration", "muted")
    params = (
        ParamSpec(name="enabled", type="bool", default=True, label="Enabled"),
        ParamSpec(name="voice", type="str", default="autumn", label="Voice", settings_key="tts_voice"),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        if not params.get("enabled", True):
            return {}
        return await scene_graph.synth_tts(state)
