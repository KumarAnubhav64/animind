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
    produces = ("audio_path", "audio_duration", "muted", "narration_cues")
    params = (
        # default None inherits the env setting (ANIMIND_TTS_ENABLED / ANIMIND_TTS_VOICE)
        ParamSpec(name="enabled", type="bool", default=None, label="Enabled", settings_key="tts_enabled"),
        ParamSpec(name="voice", type="str", default=None, label="Voice", settings_key="tts_voice"),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        if self.effective_param(params, "enabled") is False:
            return scene_graph.muted_pacing(state.get("narration") or "")
        return await scene_graph.synth_tts(state)
