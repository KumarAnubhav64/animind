"""Generate a compact diagram choice, then compile its complete scene locally."""
import logging

from langchain_core.exceptions import OutputParserException

from app.agents.llm import spec_llm
from app.agents.structured import structured_call
from app.pipeline.events import publish
from app.pipeline.pacing import cue_prompt, pace_spec
from app.pipeline.kits.draft import KitDraft
from app.pipeline.spec_compiler import compile_spec
from app.pipeline.treatment import generate_treatment, layout_preview
from app.schemas.spec import SceneSpecV2
from app.prompts.spec_coder_kits import SPEC_CODER_KITS_SYSTEM_PROMPT
from app.workflow.nodes._directed_equations import compile_directed_equations
from app.workflow.nodes._scene_common import MODEL_PARAM, PROMPT_PARAM
from app.workflow.nodes.spec_coder_v2 import SpecCoderV2Node
from app.workflow.overrides import prompt_override
from app.workflow.registry import register
from app.workflow.types import NodeContext

logger = logging.getLogger(__name__)


async def compile_kit_choice(
    model, system: str, request: str, state: dict, ctx: NodeContext,
) -> tuple[SceneSpecV2, str]:
    duration = state.get("audio_duration")
    title = state.get("title") or "Diagram"
    cues = state.get("narration_cues", [])
    if cues:
        request += cue_prompt(cues) + (
            "\nYou may add a cue_order array with one cue number per kit reveal, starting "
            "with 1 and in nondecreasing order. Omit it if the mapping is unclear."
        )
    feedback = ""
    for _ in range(2):
        try:
            draft = await structured_call(
                model, [("system", system), ("human", request + feedback)], KitDraft,
                attempts=2, project_id=state.get("project_id") or ctx.project_id, method="json_mode",
            )
            spec = pace_spec(draft.to_spec(title, duration), cues, duration)
            if issues := spec.validate_ids():
                raise ValueError("; ".join(issues))
            return spec, compile_spec(spec, duration, mode="v2")
        except (ValueError, OutputParserException) as error:
            feedback = f"\nCorrect these issues in the next JSON object: {str(error)[:600]}"
    raise ValueError(feedback.strip())


@register
class SpecCoderKitsNode(SpecCoderV2Node):
    type = "spec_coder_kits"
    label = "Spec Coder (Kits)"
    agent_label = "SpecCoder Kits"
    branches = ("next", "failed")
    params = (MODEL_PARAM("coder_model"), PROMPT_PARAM("spec_coder_kits"))

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        if directed := await compile_directed_equations(state, ctx):
            return directed
        project_id = state.get("project_id") or ctx.project_id
        title = state.get("title") or "Diagram"
        narration = state.get("narration") or ""
        visual = state.get("visual_description") or ""
        request = f"Scene title: {title}\nNarration: {narration}\nVisual brief: {visual}"
        system = prompt_override(self.type, SPEC_CODER_KITS_SYSTEM_PROMPT)
        try:
            spec, code = await compile_kit_choice(spec_llm(), system, request, state, ctx)
        except Exception as error:
            logger.warning("scene %s: compact kit generation failed (%s)",
                           state.get("scene_id"), type(error).__name__)
            return {"spec_failed": True, "spec_path": False, "spec_json": None,
                    "code": None, "fell_back": False, "spec_error": str(error)}

        spec_json = spec.dump_clean_json()
        await publish(project_id, {
            "type": "workflow", "agent": self.agent_label, "node": "specgen",
            "scene_id": state.get("scene_id"), "scene_idx": state.get("scene_idx", 0),
            "message": "Compiled a measured diagram kit from the scene narration.",
            "details": {"spec_json": spec_json, "layout": layout_preview(spec), "compiled_code": code},
        })
        return {
            "spec_json": spec_json, "code": code, "spec_path": True, "spec_failed": False,
            "spec_mode": "v2", "kit_slots_only": True, "best_spec_json": None,
            "attempts": 1, "status": "rendering",
            "treatment_md": generate_treatment(title, narration, visual, spec_json,
                                               state.get("audio_duration")),
        }

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        return "failed" if merged.get("spec_failed") else "next"
