from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from pydantic import ValidationError

from app.agents import vision_critic
from app.pipeline.checklist import build_checklist
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes._best import keep_best_render
from app.workflow.nodes._scene_common import runs_dir
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


def _frames_dir(ctx: NodeContext) -> Path | None:
    if ctx.workdir is None:
        return None
    return Path(ctx.workdir) / "runs" / f"{ctx.graph_node_id}-{ctx.visit}-frames"


def _save_candidate(video_path: str, ctx: NodeContext) -> str:
    # Merge writes the same scene_final.mp4 on each retry. Save the candidate
    # independently so restoring the best path restores the actual old video.
    directory = runs_dir(ctx)
    if directory is None:
        directory = Path(video_path).parent / "runs"
        directory.mkdir(parents=True, exist_ok=True)
    dest = directory / f"{ctx.graph_node_id}-{ctx.visit}.mp4"
    shutil.copyfile(video_path, dest)
    return str(dest)


@register
class VisionChecksNode(NodeType):
    type = "vision_checks"
    label = "Vision Checks"
    category = "Scene"
    scope = "scene"
    kind = "graph"
    legacy_name = "critique"
    agent_label = "Vision Checker"
    requires = ("video_path", "spec_json")
    produces = ("qa_failures", "qa_warning", "qa_issues", "best_video_path", "best_qa_score")
    branches = ("pass", "fail", "gave_up")
    loop_limits = {"fail": "max_attempts"}
    params = (
        ParamSpec(name="enabled", type="bool", default=None, label="Enabled", settings_key="vision_critique"),
        ParamSpec(name="relevance_uncertain_fails", type="bool", default=False,
                  label="Unsure relevance fails"),
        ParamSpec(name="max_attempts", type="int", default=2, label="Max attempts", min=1, max=5),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        update = {"qa_failures": [], "qa_issues": [], "qa_warning": None}
        if self.effective_param(params, "enabled") is False:
            return {**update, "qa_warning": "visual QA skipped: vision checks disabled"}

        spec_json = state.get("spec_json")
        try:
            spec = SceneSpecV2.model_validate_json(spec_json) if spec_json else None
        except ValidationError:
            return {**update, "qa_warning": "visual QA skipped: invalid scene spec"}
        items = build_checklist(spec, state.get("narration") or "", state.get("visual_description") or "")
        video_path = state["video_path"]
        verdict = await vision_critic.check_items(video_path, items, frames_dir=_frames_dir(ctx))
        if verdict.skipped_reason:
            return {**update, "qa_warning": verdict.skipped_reason}

        strict_ids = {item.id for item in items if item.kind == "relevance"} if params.get(
            "relevance_uncertain_fails"
        ) else set()
        failed = {
            result.item_id: result.evidence for result in verdict.results
            if result.verdict == "fail"
            or (result.verdict == "uncertain" and result.item_id in strict_ids)
        }
        failures = [
            {"item_id": item.id, "text": item.text, "object_ids": item.object_ids, "evidence": failed[item.id]}
            for item in items if item.id in failed
        ]
        score = len(failures) / len(items) if items else 0.0
        best = keep_best_render(state, video_path, score)
        save_warning = None
        if best:
            try:
                best["best_video_path"] = await asyncio.to_thread(_save_candidate, video_path, ctx)
            except OSError as exc:
                best = {}
                save_warning = f"could not save the visual QA candidate: {exc}"
        update.update(best, qa_failures=failures, qa_issues=[failure["text"] for failure in failures])
        # Every verdict (pass / fail / uncertain) for the inspector; recorded in the node-run summary only.
        texts = {item.id: item.text for item in items}
        update["check_results"] = [
            {"item_id": r.item_id, "text": texts.get(r.item_id, ""), "verdict": r.verdict, "evidence": r.evidence}
            for r in verdict.results
        ]
        update["qa_warning"] = save_warning
        if self.choose_branch({**state, **update}, params, ctx) == "gave_up":
            best_path = best.get("best_video_path") or state.get("best_video_path")
            update["video_path"] = best_path or video_path
            warning = f"visual QA still reports {len(failures)} failed checks after {ctx.visit} attempts"
            update["qa_warning"] = f"{warning}. {save_warning}" if save_warning else warning
        return update

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        if not merged.get("qa_failures"):
            return "pass"
        # A planned diagram is laid out in code from the solved question: a repair could
        # only replace it with a guess, so a complaint is kept as a warning instead.
        if merged.get("safe_kit") or merged.get("preset") or ctx.visit >= params.get("max_attempts", 2):
            return "gave_up"
        return "fail"

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        directory = _frames_dir(ctx)
        return {"frames": str(directory)} if directory is not None and directory.is_dir() else {}
