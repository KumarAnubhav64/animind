"""Turn a model's compact diagram choice into a complete scene spec."""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.pipeline.icons import resolve_icon
from app.schemas.spec import SceneSpecV2, SpecActionV2, SpecBeatV2
from .registry import get_kit


class KitDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kit: str
    slots: dict[str, Any]
    cue_order: list[int] | None = None
    focus: list[str] | None = Field(default=None, max_length=2)  # kit items to zoom on as they appear

    def to_spec(self, title: str, duration: float | None) -> SceneSpecV2:
        kit = get_kit(self.kit)
        if kit is None or kit.hidden:
            raise ValueError(f"Choose an available diagram kit, got {self.kit!r}")
        guided_by_default = kit.name == "binary_search" and "pacing" not in self.slots
        raw_slots = {**self.slots, "pacing": "guided"} if guided_by_default else self.slots
        slots = kit.Slots.model_validate(raw_slots)
        normalized = _normalize_icons(slots.model_dump(exclude_none=True))
        slots = kit.Slots.model_validate(normalized)
        diagram_id = "diagram"
        outline = kit.outline(diagram_id, slots)
        if guided_by_default and duration is not None:
            minimum = 2 + sum(cue.reveal_seconds for cue in outline.cues.values())
            if duration < minimum:
                normalized["pacing"] = "compact"
                slots = kit.Slots.model_validate(normalized)
                outline = kit.outline(diagram_id, slots)
        # Leave about half the audio for reading the finished diagram. Reveal
        # at least one new item per beat, even in short or silent scenes.
        pause = max(0, min(3, ((duration or 0) * 0.55 - 2) / len(outline.items) - 0.8))
        hold_scale = 1.0
        if outline.cues and duration is not None:
            reveal_total = sum(cue.reveal_seconds for cue in outline.cues.values())
            natural_hold = sum(cue.hold_seconds for cue in outline.cues.values())
            hold_scale = max(0.0, min(1.0, (duration - 2 - reveal_total) / natural_hold))
        if outline.equation_cameras:
            focus = set()  # equation kits already move the camera per shot
        else:
            focus = {item for item in (self.focus or []) if item in outline.items}
            if unknown := set(self.focus or []) - set(outline.items):
                raise ValueError(f"focus items must be kit items, got {sorted(unknown)}; items are {outline.items}")
        beats = []
        for index, item in enumerate(outline.items):
            action = (
                SpecActionV2(op="use_kit", id=diagram_id, kit=kit.name, slots=normalized,
                             region="full", items=[item])
                if index == 0
                else SpecActionV2(op="reveal", target=diagram_id, items=[item])
            )
            actions = [action]
            zoomed_before = index > 0 and outline.items[index - 1] in focus
            if zoomed_before:
                actions.insert(0, SpecActionV2(op="focus", target="all", seconds=0.8))
            if item in focus:
                actions.append(SpecActionV2(op="focus", target=f"{diagram_id}.{item}"))
            cue = outline.cues.get(item)
            hold = cue.hold_seconds * hold_scale if cue else pause
            if hold >= 0.2 and (cue or index < len(outline.items) - 1):
                actions.append(SpecActionV2(op="wait", seconds=round(hold, 1)))
            description = cue.description if cue else f"Reveal {item}"
            cue_index = self.cue_order[index] if self.cue_order and len(self.cue_order) == len(outline.items) else None
            beats.append(SpecBeatV2(description=description, actions=actions, narration_cue=cue_index))
        return SceneSpecV2(
            title=title,
            layout={"regions": [{"name": "full", "area": "full", "at": [0, -0.15]}]},
            beats=beats,
        )


def _normalize_icons(value: Any) -> Any:
    if isinstance(value, list):
        return [_normalize_icons(item) for item in value]
    if isinstance(value, dict):
        return {
            key: resolve_icon(item) if key == "icon" else _normalize_icons(item)
            for key, item in value.items()
        }
    return value
