from __future__ import annotations

import json
import logging
from collections import Counter

from langchain_core.exceptions import OutputParserException
from pydantic import ValidationError

from app.agents.llm import planner_llm
from app.agents.structured import structured_call
from app.pipeline.kits.registry import kit_slot_path
from app.pipeline.layout_checks import top_level_ids
from app.pipeline.pacing import pace_spec
from app.pipeline.spec_compiler import compile_spec
from app.prompts.spec_coder_kits import SPEC_CODER_KITS_SYSTEM_PROMPT
from app.prompts.spec_repair import SPEC_REPAIR_SYSTEM_PROMPT, SpecRepair, spec_repair_user_prompt
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes._layout_patch import try_layout_patch
from app.workflow.nodes._scene_common import MODEL_PARAM, PROMPT_PARAM, code_artifacts, write_run_file
from app.workflow.nodes.spec_coder_kits import compile_kit_choice
from app.workflow.overrides import prompt_override
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec

logger = logging.getLogger(__name__)


def _object_ids(spec: SceneSpecV2) -> set[str]:
    return top_level_ids(spec)


_CONTENT_FIELDS = {"text", "tex", "expr", "values", "x_range", "y_range", "offset"}


def _instructional_content(spec: SceneSpecV2) -> Counter:
    content = Counter()
    for beat in spec.beats:
        for action in beat.actions:
            fields = action.model_dump(include=_CONTENT_FIELDS, exclude_none=True)
            if fields:
                content[action.op, action.id, json.dumps(fields, sort_keys=True)] += 1
    return content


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
    params = (
        MODEL_PARAM("planner_model"), PROMPT_PARAM("spec_repair"),
        ParamSpec(name="layout_strategy", type="select", default="rewrite", label="Layout repair strategy",
                  options=["rewrite", "suggestions_first", "patch_model"]),
    )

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
        # Free drawing compiles in v1; recompiling it as v2 would change how the scene looks.
        mode = "v2" if state.get("spec_mode") == "v2" else "v1"
        try:
            current = SceneSpecV2.model_validate_json(spec_json)
        except ValidationError:
            return {"spec_path": False, "detail": "repair skipped: missing or invalid current spec"}

        named_ids = {object_id for issue in evidence for object_id in issue.get("object_ids", [])}
        protected_ids = _object_ids(current) - named_ids
        system = prompt_override("spec_repair", SPEC_REPAIR_SYSTEM_PROMPT)
        original_content = _instructional_content(current) if trigger == "layout" else None
        if original_content is not None:
            system += ("\nFor layout repair, preserve all existing instructional text, equations, and plotted data. "
                       "You may add labels to clarify existing objects.")
        if any(action.op == "use_kit" for beat in current.beats for action in beat.actions):
            system += ("\nTo fix a defect on a kit part, edit that kit's slots. "
                       "You may add or remove slot items, and may remove the whole kit only "
                       "if the evidence names its kit id.")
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

        strategy = params.get("layout_strategy", "rewrite")
        if trigger == "layout" and strategy != "rewrite" and not state.get("kit_slots_only"):
            patch_update = await try_layout_patch(current, state, ctx, mode, strategy)
            update.update(patch_update)
            if patch_update["layout_patch_result"] == "accepted":
                return update
            if strategy == "patch_model":
                return {**update, "spec_path": False, "detail": "layout patch did not pass verification"}

        if state.get("kit_slots_only"):
            action = next(action for beat in current.beats for action in beat.actions
                          if action.op == "use_kit")
            draft = {"kit": action.kit, "slots": action.slots}
            affected = [
                path for issue in evidence for child_id in issue.get("object_ids", [])
                if (path := kit_slot_path(current, child_id)) is not None
            ]
            request = (
                f"Narration: {state.get('narration') or ''}\n"
                f"Existing diagram: {json.dumps(draft, ensure_ascii=False)}\n"
                f"{trigger} evidence: {json.dumps(evidence, ensure_ascii=False)[:1800]}\n"
                f"Affected slots: {', '.join(dict.fromkeys(affected))}\n"
                "Revise the diagram to address this evidence. Return only kit and slots."
            )
            try:
                revised, code = await compile_kit_choice(
                    planner_llm(), SPEC_CODER_KITS_SYSTEM_PROMPT, request, state, ctx,
                )
            except Exception as error:
                logger.warning("compact kit repair failed: %s", type(error).__name__)
                return {**update, "spec_path": False, "detail": "compact kit repair failed"}
            if revised.dump_clean_json() == spec_json:
                return {**update, "spec_path": False, "detail": "kit repair repeated the same spec"}
            return {**update, "spec_json": revised.dump_clean_json(), "code": code}

        human = spec_repair_user_prompt(
            current, state.get("narration") or "", state.get("visual_description") or "",
            trigger, evidence,
        )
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
            if original_content is not None and (
                candidate.title != current.title or original_content - _instructional_content(candidate)
            ):
                issues = ["Layout repair must preserve the existing title, text, equations, and plotted data."]
                continue
            candidate = pace_spec(candidate, state.get("narration_cues", []), duration)
            issues = candidate.validate_ids()
            if issues:
                continue
            try:
                code = compile_spec(candidate, duration, mode=mode)
            except (TypeError, ValueError) as exc:
                issues = [str(exc)]
                continue
            return {**update, "spec_json": candidate.dump_clean_json(), "code": code}
        else:
            update["detail"] = "repair rejected: invalid revised spec"

        try:
            code = compile_spec(current, duration, mode=mode)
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
