"""Measure a spec-compiled scene and decide whether to repair its layout."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError

from app.pipeline.geometry_probe import PROBE_JSON, ProbeError, probe_scene
from app.pipeline.layout_checks import Defect, check_layout, layout_score, relations_from_spec
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes._best import keep_best_layout, revert_to_best_layout
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType, ParamSpec


def _probe_dir(ctx: NodeContext) -> Path | None:
    if ctx.workdir is None:
        return None
    return ctx.workdir / "runs" / f"{ctx.graph_node_id}-{ctx.visit}"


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
            return {"layout_defects": [], "blocking": 0, "warnings": 0, "by_check": {}}

        best = {}
        try:
            spec = SceneSpecV2.model_validate_json(spec_json)
        except ValidationError:
            defects = _coverage_error("layout check could not read the scene spec")
        else:
            measurement_options = {"check_unlabelled": True} if params.get("check_unlabelled") else {}
            defects = await _measure(state.get("code") or "", spec, ctx, **measurement_options)
            best = keep_best_layout(state, spec_json, layout_score(defects))

        serialized = [defect.model_dump() for defect in defects]
        if best:
            best["best_layout_defects"] = serialized
        blocking = sum(defect.severity == "blocking" for defect in defects)
        # Report the geometry measured by this visit's probe artifact, including
        # blocking defects that no longer gate rendering after the final attempt.
        update = {
            **best,
            "layout_defects": serialized,
            "blocking": blocking,
            "warnings": len(defects) - blocking,
            "by_check": dict(Counter(defect.check for defect in defects)),
        }
        if self.choose_branch(update, params, ctx) == "gave_up":
            candidate = {**state, **best}
            restored = revert_to_best_layout(candidate, state.get("audio_duration"))
            selected_defects = candidate.get("best_layout_defects", serialized) if restored else serialized
            update.update(restored, layout_defects=[{**defect, "severity": "warning"} for defect in selected_defects])
            selected_blocking = sum(defect.get("severity") == "blocking" for defect in selected_defects)
            update.update(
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
        directory = _probe_dir(ctx)
        probe = directory / PROBE_JSON if directory is not None else None
        return {"probe": str(probe)} if probe is not None and probe.is_file() else {}
