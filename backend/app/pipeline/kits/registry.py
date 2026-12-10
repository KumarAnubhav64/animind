"""Kit discovery, slot parsing and repair locations."""
from __future__ import annotations

from difflib import get_close_matches
from typing import TYPE_CHECKING, Any, Iterator

from pydantic import BaseModel, ValidationError

from app.pipeline.icons import ICON_NAMES, resolve_icon
from .base import Kit, KitOutline

if TYPE_CHECKING:
    from app.schemas.spec import SceneSpecV2, SpecActionV2

_KITS: dict[str, Kit] = {}


def register_kit(kit: Kit) -> Kit:
    _KITS[kit.name] = kit
    return kit


def get_kit(name: str | None) -> Kit | None:
    return _KITS.get(name) if name else None


def visible_kits() -> list[Kit]:
    return [kit for kit in _KITS.values() if not kit.hidden]


def _icon_values(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        for key, item in value.items():
            child = f"{path}.{key}" if path else key
            if key == "icon" and item is not None:
                yield child, item
            elif key != "icon":
                yield from _icon_values(item, child)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _icon_values(item, f"{path}[{index}]")


def icon_issues(slots: BaseModel) -> list[str]:
    issues = []
    for path, name in _icon_values(slots.model_dump()):
        if resolve_icon(name) is None:
            close = get_close_matches(name.strip().lower(), ICON_NAMES, n=3)
            choices = f"; try {', '.join(close)}" if close else ""
            issues.append(f"{path}: unknown icon {name!r}{choices}")
    return issues


def parse_slots(action: SpecActionV2, *, check_icons: bool = True) -> tuple[Kit, BaseModel] | list[str]:
    kit = get_kit(action.kit)
    if kit is None:
        return [f"unknown kit {action.kit!r}; available: {', '.join(kit.name for kit in visible_kits())}"]
    try:
        slots = kit.Slots.model_validate({} if action.slots is None else action.slots)
    except ValidationError as error:
        return [
            f"slots.{'.'.join(map(str, issue['loc']))}: {issue['msg']}"
            for issue in error.errors(include_url=False)
        ]
    issues = icon_issues(slots) if check_icons else []
    return issues or (kit, slots)


def kit_outline(action: SpecActionV2) -> KitOutline | None:
    if action.op != "use_kit" or not action.id:
        return None
    parsed = parse_slots(action, check_icons=False)
    if isinstance(parsed, list):
        return None
    kit, slots = parsed
    return kit.outline(action.id, slots)


def kit_slot_path(spec: SceneSpecV2, child_id: str) -> str | None:
    for beat in spec.beats:
        for action in beat.actions:
            outline = kit_outline(action)
            if outline:
                for child in outline.children:
                    if child.id == child_id:
                        return f"kit {action.id}, {child.slot_path}"
    return None
