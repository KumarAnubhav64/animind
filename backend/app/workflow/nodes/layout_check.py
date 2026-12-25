"""Measure a spec-compiled scene and decide whether to repair its layout."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError

from app.pipeline.geometry_probe import PROBE_JSON, ProbeError, probe_scene
from app.pipeline.spec_compiler import compile_spec
from app.pipeline.layout_checks import Defect, check_layout, layout_score, relations_from_spec
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes._best import keep_best_layout, revert_to_best_layout
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


def _probe_dir(ctx: NodeContext) -> Path | None:
    if ctx.workdir is None:
        return None
    return ctx.workdir / "runs" / f"{ctx.graph_node_id}-{ctx.visit}"


def _probe_artifact(ctx: NodeContext) -> str | None:
    directory = _probe_dir(ctx)
    probe = directory / PROBE_JSON if directory is not None else None
    return str(probe) if probe is not None and probe.is_file() else None


def _coverage_error(detail: str) -> list[Defect]:
    return [Defect(check="coverage", severity="blocking", object_ids=[], detail=detail)]


async def _measure(
    code: str, spec: SceneSpecV2, ctx: NodeContext, *, check_unlabelled: bool = False,
) -> list[Defect]:
    try:
        directory = _probe_dir(ctx)
        if directory is None:
            with TemporaryDirectory(prefix="animind-layout-") as temp_dir:
                probe = await probe_scene(code, Path(temp_dir))
        else:
            probe = await probe_scene(code, directory)
    except (ProbeError, OSError) as exc:
        return _coverage_error(f"probe failed: {exc}")
    return check_layout(probe, relations_from_spec(spec), check_unlabelled=check_unlabelled)


# Lines v1_tags adds for the probe; they name objects and beats but draw nothing.
_PROBE_ONLY = re.compile(r"_tag\(|^\s*self\.spec_beat = \d+\s*$")


def _tagged_v1(code: str, spec: SceneSpecV2, state: dict) -> str:
    """Code the probe can name objects in, drawing exactly what will render.

    Free drawing compiles untagged v1 code, so the probe could not say which objects
    overlap. v1_tags draws the same picture with spec ids; it is used only when removing
    its probe-only lines gives back this scene's code, so edited code is measured as written.
    """
    if state.get("spec_mode") == "v2" or "_tag(" in code:
        return code
    try:
        tagged = compile_spec(spec, state.get("audio_duration"), mode="v1_tags")
    except (TypeError, ValueError):
        return code
    untagged = "".join(line for line in tagged.splitlines(keepends=True) if not _PROBE_ONLY.search(line))
    return tagged if untagged == code else code


@register
class LayoutCheckNode(NodeType):
    type = "layout_check"
    label = "Layout Check"
    category = "Scene"
    scope = "scene"
    legacy_name = "render"
    agent_label = "Layout Checker"
    requires = ("code", "spec_json")
    produces = ("layout_defects", "best_spec_json", "best_layout_score")
    branches = ("ok", "defects", "gave_up")
    loop_limits = {"defects": "max_attempts"}
    params = (
        ParamSpec(name="max_attempts", type="int", default=4, label="Max attempts", min=1, max=8),
        ParamSpec(name="check_unlabelled", type="bool", default=False, label="Require object labels"),
    )

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        spec_json = state.get("spec_json")
        if state.get("spec_path") is False or not spec_json:
            return {"layout_defects": [], "layout_warning": None, "blocking": 0, "warnings": 0, "by_check": {}}

        check_unlabelled = bool(params.get("check_unlabelled"))
        best = {}
        reused = False
        probe_artifact = None
        try:
            spec = SceneSpecV2.model_validate_json(spec_json)
        except ValidationError:
            defects = _coverage_error("layout check could not read the scene spec")
        else:
            code = state.get("code") or ""
            saved_defects = state.get("best_layout_defects")
            if (
                spec_json == state.get("best_spec_json")
                and code == state.get("best_layout_code")
                and check_unlabelled == state.get("best_layout_check_unlabelled")
                and saved_defects is not None
            ):
                reused = True
                probe_artifact = state.get("best_layout_probe")
                defects = [Defect.model_validate(defect) for defect in saved_defects]
            else:
                defects = await _measure(
                    _tagged_v1(code, spec, state), spec, ctx, check_unlabelled=check_unlabelled,
                )
                if not any(d.check == "coverage" and not d.object_ids for d in defects):
                    probe_artifact = _probe_artifact(ctx)
                    previous = state if check_unlabelled == state.get("best_layout_check_unlabelled") else {}
                    best = keep_best_layout(previous, spec_json, code, layout_score(defects))
                    if best:
                        best.update(best_layout_check_unlabelled=check_unlabelled, best_layout_probe=probe_artifact)

        serialized = [defect.model_dump() for defect in defects]
        if best:
            best["best_layout_defects"] = serialized
        blocking = sum(defect.severity == "blocking" for defect in defects)
        # Keep the score and probe artifact bound to the selected candidate.
        update = {
            **best,
            "layout_defects": serialized,
            "layout_warning": None,
            "layout_check_unlabelled": check_unlabelled,
            "layout_probe_reused": True if reused else None,
            "layout_probe_artifact": probe_artifact,
            "blocking": blocking,
            "warnings": len(defects) - blocking,
            "by_check": dict(Counter(defect.check for defect in defects)),
        }
        if self.choose_branch(update, params, ctx) == "gave_up":
            candidate = {**state, **best}
            restored = (revert_to_best_layout(candidate)
                        if candidate.get("best_layout_check_unlabelled") == check_unlabelled else {})
            if restored:
                update["layout_probe_artifact"] = candidate.get("best_layout_probe")
            selected_defects = candidate.get("best_layout_defects", serialized) if restored else serialized
            update.update(restored, layout_defects=[{**defect, "severity": "warning"} for defect in selected_defects])
            selected_blocking = sum(defect.get("severity") == "blocking" for defect in selected_defects)
            update.update(
                layout_warning=f"Layout review reached its retry limit with {selected_blocking} blocking findings.",
                blocking=selected_blocking, warnings=len(selected_defects) - selected_blocking,
                by_check=dict(Counter(defect.get("check") for defect in selected_defects)),
            )
        return update

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        if not merged["blocking"]:
            return "ok"
        return "gave_up" if ctx.visit >= params["max_attempts"] else "defects"

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        if merged.get("spec_path") is False or not merged.get("spec_json"):
            return {}
        artifact = merged.get("layout_probe_artifact")
        return {"probe": artifact} if artifact else {}
