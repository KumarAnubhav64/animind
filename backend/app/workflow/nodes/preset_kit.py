"""Preset Kit: draws a scene from the diagram planned with its storyboard."""
import logging

from app.pipeline.events import publish
from app.pipeline.kits.draft import KitDraft
from app.pipeline.pacing import pace_spec
from app.pipeline.spec_compiler import compile_spec
from app.pipeline.treatment import generate_treatment, layout_preview
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType

logger = logging.getLogger(__name__)


@register
class PresetKitNode(NodeType):
    type = "preset_kit"
    label = "Preset Kit"
    category = "Scene"
    scope = "scene"
    agent_label = "SpecCoder Kits"
    requires = ("narration",)
    produces = ("spec_json", "code")
    branches = ("next", "none")

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        planned = state.get("kit_draft")
        if not planned:
            return {"preset": False}
        duration = state.get("audio_duration")
        title = state.get("title") or "Diagram"
        try:
            draft = KitDraft.model_validate(planned)
            spec = pace_spec(draft.to_spec(title, duration), state.get("narration_cues", []), duration)
            if issues := spec.validate_ids():
                raise ValueError("; ".join(issues))
            code = compile_spec(spec, duration, mode="v2")
        except Exception as error:  # noqa: BLE001
            logger.warning("scene %s: planned diagram did not compile (%s); choosing a kit instead",
                           state.get("scene_id"), error)
            return {"preset": False}
        spec_json = spec.dump_clean_json()
        project_id = state.get("project_id") or ctx.project_id
        await publish(project_id, {
            "type": "workflow", "agent": self.agent_label, "node": "specgen",
            "scene_id": state.get("scene_id"), "scene_idx": state.get("scene_idx", 0),
            "message": "Drew the scene from its planned diagram.",
            "details": {"spec_json": spec_json, "layout": layout_preview(spec), "compiled_code": code},
        })
        return {
            "preset": True, "spec_json": spec_json, "code": code, "spec_path": True, "spec_failed": False,
            "spec_mode": "v2", "kit_slots_only": True, "best_spec_json": None, "attempts": 1,
            "status": "rendering",
            "treatment_md": generate_treatment(title, state.get("narration") or "",
                                               state.get("visual_description") or "", spec_json, duration),
        }

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        return "next" if merged.get("preset") else "none"
