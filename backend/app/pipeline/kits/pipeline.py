"""Ordered process with one labelled tile per step."""
from typing import Literal

from pydantic import Field

from .base import ChildSpec, IconName, Kit, KitLabel, KitNote, KitOutline, SlotsModel, add_tile
from .registry import register_kit


class Step(SlotsModel):
    label: KitLabel
    icon: IconName = None
    note: KitNote | None = None


class PipelineSlots(SlotsModel):
    steps: list[Step] = Field(min_length=2, max_length=5)
    direction: Literal["right", "down"] = "right"


class Pipeline(Kit):
    name = "pipeline"
    use_when = "a process or flow with ordered steps"
    Slots = PipelineSlots

    def outline(self, kit_id, slots):
        outline = KitOutline()
        for index, step in enumerate(slots.steps, 1):
            item = f"step{index}"
            child = f"{kit_id}.{item}"
            path = f"steps[{index - 1}]"
            first = len(outline.children)
            add_tile(outline, child, path, step.icon)
            if step.note:
                outline.children.append(ChildSpec(f"{child}.note", "text", f"{path}.note"))
            if index > 1:
                edge = f"{kit_id}.e{index - 1}"
                outline.children.append(ChildSpec(edge, "connector", path))
                outline.connector_ends[edge] = (f"{kit_id}.step{index - 1}", child)
            outline.items.append(item)
            outline.item_children[item] = [part.id for part in outline.children[first:]]
        labels = " → ".join(step.label for step in slots.steps)
        outline.checks.append((f"The diagram shows the steps {labels} in order.", [
            f"{kit_id}.{item}" for item in outline.items
        ]))
        return outline

    def emit(self, kit_id, slots, region, out):
        vertical = slots.direction == "down" or region in {"left", "right"}
        direction = "DOWN" if vertical else "RIGHT"
        opposite = "UP" if vertical else "LEFT"
        width = (5.8 if region == "full" else 3.9) if vertical else (2.1 if len(slots.steps) == 5 else 2.4)
        tiles = [
            out.tile(f"{kit_id}.step{index}", step.label, step.icon, "#245671",
                     width=width, height=0.55 if vertical else 1.55, compact=vertical)
            for index, step in enumerate(slots.steps, 1)
        ]
        out.line(
            f"VGroup({', '.join(tiles)}).arrange({direction}, "
            f"buff={0.21 if vertical else 0.55}, aligned_edge=LEFT if {vertical!r} else DOWN)"
        )
        for index, (step, tile) in enumerate(zip(slots.steps, tiles), 1):
            if step.note:
                note = out.text(f"{kit_id}.step{index}.note", step.note, 2.2 if vertical else width)
                edge = "RIGHT" if vertical else "DOWN"
                out.line(f"{note}.next_to({tile}, {edge}, buff=0.23)")
            if index > 1:
                previous = tiles[index - 2]
                out.object(
                    f"{kit_id}.e{index - 1}", "connector",
                    f"always_redraw(lambda: Arrow({previous}.get_edge_center({direction}), "
                    f"{tile}.get_edge_center({opposite}), buff=0.04, stroke_width=3, color=GREY_B))",
                )


register_kit(Pipeline())
