"""Turn a model's compact diagram choice into a complete scene spec."""
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.pipeline.icons import resolve_icon
from app.schemas.spec import SceneSpecV2, SpecActionV2, SpecBeatV2
from .registry import get_kit


class KitDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kit: str
    slots: dict[str, Any]

    def to_spec(self, title: str, duration: float | None) -> SceneSpecV2:
        kit = get_kit(self.kit)
        if kit is None or kit.hidden:
            raise ValueError(f"Choose an available diagram kit, got {self.kit!r}")
        slots = kit.Slots.model_validate(self.slots)
        normalized = _normalize_icons(slots.model_dump(exclude_none=True))
        slots = kit.Slots.model_validate(normalized)
        diagram_id = "diagram"
        outline = kit.outline(diagram_id, slots)
        # Leave about half the audio for reading the finished diagram. Reveal
        # at least one new item per beat, even in short or silent scenes.
        pause = max(0, min(3, ((duration or 0) * 0.55 - 2) / len(outline.items) - 0.8))
        beats = []
        for index, item in enumerate(outline.items):
            action = (
                SpecActionV2(op="use_kit", id=diagram_id, kit=kit.name, slots=normalized,
                             region="full", items=[item])
                if index == 0
                else SpecActionV2(op="reveal", target=diagram_id, items=[item])
            )
            actions = [action]
            if pause >= 0.2 and index < len(outline.items) - 1:
                actions.append(SpecActionV2(op="wait", seconds=round(pause, 1)))
            beats.append(SpecBeatV2(description=f"Reveal {item}", actions=actions))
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
