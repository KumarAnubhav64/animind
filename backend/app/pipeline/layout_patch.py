"""Position-only repairs for measured overlap and out-of-frame defects."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.pipeline.layout_checks import SAFE_X0, SAFE_X1, SAFE_Y0, SAFE_Y1, Defect, layout_score
from app.schemas.spec import SceneSpecV2, SpecActionV2

_MOVABLE_OPS = {"add_text", "add_equation", "add_shape", "add_asset"}
_POSITION_CHECKS = {"overlap", "out_of_frame"}


class PositionEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    at: tuple[
        Annotated[float, Field(ge=SAFE_X0, le=SAFE_X1)],
        Annotated[float, Field(ge=SAFE_Y0, le=SAFE_Y1)],
    ]


class LayoutPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edits: list[PositionEdit] = Field(max_length=8)


def editable_positions(spec: SceneSpecV2, defects: list[Defect]) -> dict[str, SpecActionV2]:
    affected = {
        oid for defect in defects
        if defect.severity == "blocking" and defect.check in _POSITION_CHECKS
        for oid in defect.object_ids
    }
    actions: dict[str, list[SpecActionV2]] = {}
    for beat in spec.beats:
        for action in beat.actions:
            if action.id in affected and action.op in _MOVABLE_OPS:
                actions.setdefault(action.id, []).append(action)
    return {oid: matches[0] for oid, matches in actions.items() if len(matches) == 1}


def apply_layout_patch(spec: SceneSpecV2, defects: list[Defect], patch: LayoutPatch) -> SceneSpecV2:
    candidate = spec.model_copy(deep=True)
    editable = editable_positions(candidate, defects)
    seen: set[str] = set()
    for edit in patch.edits:
        action = editable.get(edit.id)
        if action is None or edit.id in seen:
            raise ValueError(f"position edit targets an ineligible or repeated object: {edit.id}")
        seen.add(edit.id)
        action.at = list(edit.at)
    if candidate == spec:
        raise ValueError("position patch did not change the scene")
    return candidate


def suggested_layout_patch(defects: list[Defect], eligible: set[str]) -> LayoutPatch:
    edits: dict[str, PositionEdit] = {}
    for defect in defects:
        if defect.severity != "blocking" or defect.check not in _POSITION_CHECKS:
            continue
        suggestion = defect.suggestion or {}
        oid = suggestion.get("id") or (defect.object_ids[0] if len(defect.object_ids) == 1 else None)
        if oid not in eligible or oid in edits or "at" not in suggestion:
            continue
        edits[oid] = PositionEdit(id=oid, at=suggestion["at"])
        if len(edits) == 8:
            break
    return LayoutPatch(edits=list(edits.values()))


def layout_patch_improves(before: list[Defect], after: list[Defect]) -> bool:
    def blocking(defects: list[Defect]) -> set[tuple]:
        return {
            (defect.check, defect.beat, tuple(sorted(defect.object_ids)))
            for defect in defects if defect.severity == "blocking"
        }

    return blocking(after) < blocking(before) and layout_score(after) < layout_score(before)
