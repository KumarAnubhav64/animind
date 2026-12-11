"""Structured response and instructions for repairing a scene spec."""

import json

from pydantic import BaseModel, Field

from app.pipeline.kits.registry import kit_slot_path
from app.schemas.spec import SceneSpecV2


class SpecRepair(BaseModel):
    spec: SceneSpecV2 = Field(description="The full revised scene specification")
    changes: list[str] = Field(description="Defect descriptions followed by their corresponding fixes")
    preserve: list[str] = Field(description="Ids of objects to preserve")


SPEC_REPAIR_SYSTEM_PROMPT = """\
Repair a declarative SceneSpec v2 for an educational animation. In changes,
first describe each reported issue, including its object ids or render error,
then explain the corresponding edit. Put the full revised scene in spec and
list the object ids to preserve in preserve.

Keep the scene's narration, visual intent, beat order, and unrelated objects.
Delete or rename an object only if the repair evidence explicitly lists its
id and the fix requires it. Add objects when needed to show a missing visual
idea. Keep references valid and apply fixes to scene specification fields.

For layout issues use absolute positions and sizes from suggestions where
appropriate. Keep content in x ∈ [-6.75, 6.75] and y ∈ [-2.5, 2.2], allowing
at least 0.2 units between unrelated objects. Keep connectors bound to named
endpoints and labels placed by relation to their targets.
"""


def spec_repair_user_prompt(
    spec: SceneSpecV2,
    narration: str,
    visual_description: str,
    trigger: str,
    evidence: list[dict],
) -> str:
    annotated = []
    for defect in evidence:
        paths = [path for oid in defect.get("object_ids", ()) if (path := kit_slot_path(spec, oid))]
        annotated.append({**defect, "kit_slots": paths} if paths else defect)
    return (
        f"Repair trigger: {trigger}\n"
        f"Repair evidence: {json.dumps(annotated, ensure_ascii=False)}\n\n"
        f"Narration: {narration}\n"
        f"Visual intent: {visual_description}\n\n"
        f"Current spec: {spec.model_dump_json(by_alias=True, exclude_none=True)}\n\n"
        "Describe the issue and its fix in changes, return the full revised spec, "
        "and list preserved ids in preserve."
    )
