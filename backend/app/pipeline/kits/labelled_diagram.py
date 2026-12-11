"""A central object with labelled callouts."""
from collections import defaultdict
from typing import Literal

from pydantic import Field, model_validator

from .base import ChildSpec, IconName, Kit, KitLabel, KitOutline, SlotsModel, add_tile
from .registry import register_kit


class Centre(SlotsModel):
    label: KitLabel
    icon: IconName = None


class Part(SlotsModel):
    label: KitLabel
    side: Literal["left", "right", "top", "bottom"] | None = None


class DiagramSlots(SlotsModel):
    center: Centre
    parts: list[Part] = Field(min_length=2, max_length=6)

    @model_validator(mode="after")
    def limit_side_count(self):
        for side in ("left", "right", "top", "bottom"):
            if sum(part.side == side for part in self.parts) > 3:
                raise ValueError(f"at most 3 callouts on the {side} side")
        return self


class LabelledDiagram(Kit):
    name = "labelled_diagram"
    use_when = "one main object with named parts"
    Slots = DiagramSlots

    def outline(self, kit_id, slots):
        centre = f"{kit_id}.center"
        outline = KitOutline(items=["center"])
        add_tile(outline, centre, "center", slots.center.icon)
        outline.item_children["center"] = [child.id for child in outline.children]
        for index, part in enumerate(slots.parts, 1):
            item = f"part{index}"
            label = f"{kit_id}.{item}"
            edge = f"{kit_id}.e{index}"
            path = f"parts[{index - 1}].label"
            outline.children.extend([ChildSpec(label, "label", path),
                                     ChildSpec(edge, "connector", path)])
            outline.items.append(item)
            outline.item_children[item] = [label, edge]
            outline.connector_ends[edge] = (label, centre)
        labels = ", ".join(part.label for part in slots.parts)
        outline.checks.append((f"{slots.center.label} is shown with labelled parts: {labels}.",
                               [centre, *(f"{kit_id}.{item}" for item in outline.items[1:])]))
        return outline

    def emit(self, kit_id, slots, region, out):
        centre = out.tile(f"{kit_id}.center", slots.center.label, slots.center.icon,
                          "#265A58", width=2.7, height=1.65)
        explicit = {side: sum(part.side == side for part in slots.parts)
                    for side in ("left", "right")}
        groups = defaultdict(list)
        unspecified = 0
        for index, part in enumerate(slots.parts, 1):
            side = part.side
            if side is None:
                preferred = ("left", "right")[unspecified % 2]
                other = "right" if preferred == "left" else "left"
                side = preferred if explicit[preferred] < 3 else other
                explicit[side] += 1
                unspecified += 1
            label = out.text(f"{kit_id}.part{index}", part.label,
                             1.85 if region != "full" else 2.45, size=24, kind="label")
            groups[side].append((index, label))

        directions = {"left": ("LEFT", "RIGHT"), "right": ("RIGHT", "LEFT"),
                      "top": ("UP", "DOWN"), "bottom": ("DOWN", "UP")}
        for side, parts in groups.items():
            direction, opposite = directions[side]
            stack = "DOWN" if side in {"left", "right"} else "RIGHT"
            labels = ", ".join(label for _, label in parts)
            out.line(f"VGroup({labels}).arrange({stack}, buff=0.28)"
                     f".next_to({centre}, {direction}, buff=0.58)")
            axis = 1 if stack == "DOWN" else 0
            offset = "UP" if axis == 1 else "RIGHT"
            for rank, (index, label) in enumerate(parts):
                adjustment = (rank - (len(parts) - 1) / 2) * (-0.34 if axis == 1 else 0.54)
                out.object(
                    f"{kit_id}.e{index}", "connector",
                    f"Line({centre}.get_edge_center({direction}) + {adjustment} * {offset}, "
                    f"{label}.get_edge_center({opposite}), buff=0.06, color=GREY_B)",
                )


register_kit(LabelledDiagram())
