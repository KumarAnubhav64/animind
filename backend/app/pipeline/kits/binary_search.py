"""A fixed-position array trace for binary search."""
from dataclasses import dataclass
from typing import Annotated

from pydantic import Field, model_validator

from .base import ChildSpec, Kit, KitOutline, SlotsModel
from .registry import register_kit


SearchValue = Annotated[int, Field(strict=True, ge=-9999, le=9999)]


class BinarySearchSlots(SlotsModel):
    values: list[SearchValue] = Field(min_length=1, max_length=15)
    target: SearchValue

    @model_validator(mode="after")
    def check_sorted(self):
        if any(left > right for left, right in zip(self.values, self.values[1:])):
            raise ValueError("binary search values must be sorted in ascending order")
        return self


@dataclass(frozen=True)
class SearchStep:
    low: int
    high: int
    middle: int
    next_low: int
    next_high: int

    @property
    def count(self) -> int:
        return self.high - self.low + 1


def search_steps(values: list[int], target: int) -> list[SearchStep]:
    low, high = 0, len(values) - 1
    steps = []
    while low <= high:
        middle = (low + high) // 2
        value = values[middle]
        next_low = middle + 1 if value < target else low
        next_high = middle - 1 if value > target else high
        steps.append(SearchStep(low, high, middle, next_low, next_high))
        if value == target:
            break
        low, high = next_low, next_high
    return steps


def step_note(step: SearchStep, values: list[int], target: int) -> str:
    mid = values[step.middle]
    count = f"{step.count} candidate{'s' if step.count != 1 else ''}"
    if mid == target:
        return f"{count}  ·  {mid} = {target}  ·  Found"
    comparison = "<" if mid < target else ">"
    if step.next_low > step.next_high:
        return f"{count}  ·  {mid} {comparison} {target}  ·  No candidates left"
    direction = "right" if mid < target else "left"
    remaining = step.next_high - step.next_low + 1
    return f"{count}  ·  {mid} {comparison} {target}  ·  Keep {direction} ({remaining})"


class BinarySearch(Kit):
    name = "binary_search"
    use_when = "show each midpoint and shrinking candidate range in a sorted array"
    Slots = BinarySearchSlots

    def outline(self, kit_id, slots):
        outline = KitOutline()
        steps = search_steps(slots.values, slots.target)
        for index, _ in enumerate(steps, 1):
            item = f"step{index}"
            prefix = f"{kit_id}.{item}"
            first = len(outline.children)
            for col, _ in enumerate(slots.values):
                cell = f"{prefix}.cell{col + 1}"
                label = f"{cell}.label"
                path = f"values[{col}]"
                outline.children.extend([ChildSpec(cell, "kit_tile", path),
                                         ChildSpec(label, "label", path)])
                outline.label_target[label] = cell
            status = f"{prefix}.status"
            outline.children.append(ChildSpec(status, "text", "target"))
            outline.items.append(item)
            outline.item_children[item] = [child.id for child in outline.children[first:]]
        sizes = ", ".join(str(step.count) for step in steps)
        outline.checks.append((
            f"Rows show binary search for {slots.target}. The highlighted candidate counts are "
            f"{sizes}; each row highlights the midpoint and dims the excluded values.",
            [f"{kit_id}.{item}.status" for item in outline.items],
        ))
        return outline

    def emit(self, kit_id, slots, region, out):
        width = min(1.0, 11.6 / len(slots.values) - 0.11)
        rows = []
        for index, step in enumerate(search_steps(slots.values, slots.target), 1):
            prefix = f"{kit_id}.step{index}"
            cells = []
            for col, value in enumerate(slots.values):
                cell = f"{prefix}.cell{col + 1}"
                active = step.low <= col <= step.high
                fill, border, text_color = "#163D52", "#539EBB", "#F4F8FA"
                if col == step.middle:
                    if value == slots.target:
                        fill, border = "#20503C", "#73D9A7"
                    else:
                        fill, border = "#563D1F", "#F4C36B"
                elif not active:
                    fill, border, text_color = "#23262A", "#3C4248", "#818A94"
                panel = out.var(cell)
                label = out.var(f"{cell}.label")
                out.line(f"{panel} = RoundedRectangle(width={width:.4f}, height=0.58, "
                         f"corner_radius=0.08, color={border!r}, stroke_width=2.5, "
                         f"fill_color={fill!r}, fill_opacity=1)")
                out.tag(panel, cell, "kit_tile")
                out.line(f"{label} = Text({str(value)!r}, font_size=27, color={text_color!r})")
                out.line(f"_fit({label}, {width - 0.10:.4f}, 0.42)")
                out.tag(label, f"{cell}.label", "label")
                # Animate the panel and its value together as one kit tile.
                tile = out.var(f"{cell}__tile")
                out.line(f"{tile} = VGroup({panel}, {label}.move_to({panel}))")
                out.line(f"{panel} = {tile}")
                out.roots.append(panel)
                cells.append(panel)
            strip = out.var(f"{prefix}__array")
            out.line(f"{strip} = VGroup({', '.join(cells)}).arrange(RIGHT, buff=0.11)")
            status = out.text(f"{prefix}.status", step_note(step, slots.values, slots.target), 10.5, size=26)
            out.line(f"{status}.next_to({strip}, DOWN, buff=0.11)")
            rows.append(f"VGroup({strip}, {status})")
        band = out.var(f"{kit_id}__rows")
        out.line(f"{band} = VGroup({', '.join(rows)}).arrange(DOWN, buff=0.28)")
        # Align all arrays even when a row's status line wraps wider than its cells.
        for index in range(1, len(rows) + 1):
            prefix = f"{kit_id}.step{index}"
            strip = out.var(f"{prefix}__array")
            status = out.var(f"{prefix}.status")
            out.line(f"{strip}.set_x(0)")
            out.line(f"{status}.set_x(0)")


register_kit(BinarySearch())
