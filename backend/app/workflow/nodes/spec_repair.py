from __future__ import annotations

import logging

from langchain_core.exceptions import OutputParserException
from pydantic import ValidationError

from app.agents.llm import planner_llm
from app.agents.structured import structured_call
from app.pipeline.layout_checks import top_level_ids
from app.pipeline.spec_compiler import compile_spec
from app.prompts.spec_repair import SPEC_REPAIR_SYSTEM_PROMPT, SpecRepair, spec_repair_user_prompt
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes._scene_common import MODEL_PARAM, PROMPT_PARAM, code_artifacts, write_run_file
from app.workflow.overrides import prompt_override
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType

logger = logging.getLogger(__name__)


def _object_ids(spec: SceneSpecV2) -> set[str]:
    return top_level_ids(spec)


@register
class SpecRepairNode(NodeType):
    type = "spec_repair"
    label = "Spec Repair"
    category = "Scene"
    scope = "scene"
    legacy_name = "fix"
    agent_label = "Spec Repairer"
    requires = ("spec_json",)
    produces = ("spec_json", "code", "spec_path")
    branches = ("recheck", "fallback")
    params = (MODEL_PARAM("planner_model"), PROMPT_PARAM("spec_repair"))

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        if state.get("safe_kit"):
            return {"spec_path": False, "detail": "safe kit is not repaired"}
        render_repairs = state.get("render_spec_repairs") or 0
        if state.get("layout_defects"):
            trigger, evidence = "layout", state["layout_defects"]
        elif state.get("qa_failures"):
            trigger, evidence = "vision", state["qa_failures"]
        elif state.get("error") and render_repairs < 1:
            trigger, evidence = "render", [{"error": state["error"], "object_ids": []}]
        else:
            return {"spec_path": False}

        spec_json = state.get("spec_json")
        try:
            current = SceneSpecV2.model_validate_json(spec_json)
        except ValidationError:
            return {"spec_path": False, "detail": "repair skipped: missing or invalid current spec"}

        named_ids = {object_id for issue in evidence for object_id in issue.get("object_ids", [])}
        protected_ids = _object_ids(current) - named_ids
        system = prompt_override("spec_repair", SPEC_REPAIR_SYSTEM_PROMPT)
        if any(action.op == "use_kit" for beat in current.beats for action in beat.actions):
            system += ("\nTo fix a defect on a kit part, edit that kit's slots. "
                       "You may add or remove slot items, and may remove the whole kit only "
                       "if the evidence names its kit id.")
        human = spec_repair_user_prompt(
            current, state.get("narration") or "", state.get("visual_description") or "",
            trigger, evidence,
        )
        duration = state.get("audio_duration")
        update = {
            "spec_path": True,
            "layout_defects": [],
            "qa_failures": [],
            "repair_trigger": trigger,
        }
        if trigger == "render":
            update["render_spec_repairs"] = render_repairs + 1
        if trigger == "vision":
            # The repaired spec starts a new layout lineage: a later layout gave_up must not
            # revert to a pre-vision candidate that already failed the vision checks.
            update.update(best_spec_json=None, best_layout_score=None, best_layout_defects=[])

        issues: list[str] = []
        for _ in range(2):
            request = human
            if issues:
                request += "\n\nFix these issues from the previous reply:\n- " + "\n- ".join(issues)
            try:
                reply = await structured_call(
                    planner_llm(), [("system", system), ("human", request)], SpecRepair,
                    project_id=state.get("project_id") or ctx.project_id,
                )
            except (OutputParserException, ValidationError) as exc:
                issues = [str(exc)]
                continue
            except Exception:
                logger.warning("Spec repair planner call failed", exc_info=True)
                update["detail"] = "repair skipped: planner call failed"
                break

            candidate = reply.spec
            removed = protected_ids - _object_ids(candidate)
            if removed:
                update["detail"] = f"repair rejected: removed {', '.join(sorted(removed))}"
                break
            issues = candidate.validate_ids()
            if issues:
                continue
            try:
                code = compile_spec(candidate, duration, mode="v2")
            except (TypeError, ValueError) as exc:
                issues = [str(exc)]
                continue
            return {**update, "spec_json": candidate.dump_clean_json(), "code": code}
        else:
            update["detail"] = "repair rejected: invalid revised spec"

        try:
            code = compile_spec(current, duration, mode="v2")
        except (TypeError, ValueError):
            return {**update, "spec_path": False, "detail": "repair failed: current spec could not be compiled"}
        return {**update, "spec_json": spec_json, "code": code}

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        return "recheck" if merged.get("spec_path") else "fallback"

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        out = code_artifacts(merged, ctx)
        spec = write_run_file(ctx, ".spec.json", merged.get("spec_json"))
        if spec:
            out["spec"] = spec
        return out
