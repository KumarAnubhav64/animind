"""Typed kit slots and geometry relationships, independent of Manim."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

if TYPE_CHECKING:
    from .emitter import KitEmitter


def _four_words(label: str) -> str:
    if len(label.split()) > 4:
        raise ValueError("use at most 4 words")
    return label


KitLabel = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=28),
    AfterValidator(_four_words),
]
KitNote = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
IconName = str | None


class SlotsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


@dataclass
class ChildSpec:
    id: str
    kind: str
    slot_path: str


@dataclass(frozen=True)
class KitCue:
    description: str
    reveal_seconds: float
    hold_seconds: float


@dataclass(frozen=True)
class KitMotion:
    """Animation an item plays when it is revealed, in place of a plain fade-in.

    ``lines`` are Manim statements as (code, seconds) pairs; a line that plays an
    animation ends with ``run_time=<seconds>)`` so pacing can compress it. The
    lines must add the item's children to the scene themselves.
    """
    lines: tuple[tuple[str, float], ...]


@dataclass
class KitOutline:
    children: list[ChildSpec] = field(default_factory=list)
    label_target: dict[str, str] = field(default_factory=dict)
    connector_ends: dict[str, tuple[str, str]] = field(default_factory=dict)
    items: list[str] = field(default_factory=list)
    item_children: dict[str, list[str]] = field(default_factory=dict)
    checks: list[tuple[str, list[str]]] = field(default_factory=list)
    overlap_pairs: list[tuple[str, str]] = field(default_factory=list)
    coordinate_vectors: dict[str, tuple[str, int, int]] = field(default_factory=dict)
    equation_cameras: dict[str, str] = field(default_factory=dict)
    cues: dict[str, KitCue] = field(default_factory=dict)
    motions: dict[str, KitMotion] = field(default_factory=dict)

    def select_items(self, requested: list[str] | str | None) -> list[str]:
        if requested is None or requested == "all" or "all" in requested:
            return self.items
        return [item for item in self.items if item in requested]


class Kit(ABC):
    name: str
    use_when: str
    hidden = False
    Slots: type[BaseModel]

    @abstractmethod
    def outline(self, kit_id: str, slots: BaseModel) -> KitOutline: ...

    @abstractmethod
    def emit(self, kit_id: str, slots: BaseModel, region: str, out: KitEmitter) -> None: ...


def add_tile(outline: KitOutline, child_id: str, path: str, icon: str | None,
             label_field: str = "label") -> None:
    from app.pipeline.icons import resolve_icon

    outline.children.extend([
        ChildSpec(child_id, "kit_tile", path),
        ChildSpec(f"{child_id}.label", "label", f"{path}.{label_field}"),
    ])
    outline.label_target[f"{child_id}.label"] = child_id
    if resolve_icon(icon):
        icon_id = f"{child_id}.icon"
        outline.children.append(ChildSpec(icon_id, "asset", f"{path}.icon"))
        outline.label_target[icon_id] = child_id
