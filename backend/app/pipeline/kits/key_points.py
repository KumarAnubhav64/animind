"""Internal deterministic fallback for a scene's narration."""
from pydantic import Field

from app.pipeline.icons import resolve_icon
from .base import ChildSpec, IconName, Kit, KitNote, KitOutline, SlotsModel, add_tile
from .registry import register_kit


class KeyPointsSlots(SlotsModel):
    heading: KitNote
    lines: list[KitNote] = Field(min_length=1, max_length=3)
    icon: IconName = None


class KeyPoints(Kit):
    name = "key_points"
    use_when = "deterministic narration fallback"
    hidden = True
    Slots = KeyPointsSlots

    def outline(self, kit_id, slots):
        outline = KitOutline()
        for index, line in enumerate(slots.lines, 1):
            item = f"line{index}"
            child = f"{kit_id}.{item}"
            path = f"lines[{index - 1}]"
            start = len(outline.children)
            if index == 1 and resolve_icon(slots.icon):
                add_tile(outline, f"{kit_id}.heading", "heading", slots.icon)
                outline.children[start + 1].slot_path = "heading"
                outline.children[start + 2].slot_path = "icon"
            outline.children.append(ChildSpec(child, "text", path))
            outline.items.append(item)
            outline.item_children[item] = [part.id for part in outline.children[start:]]
            outline.checks.append((f"The frame shows: {line}", [child]))
        return outline

    def emit(self, kit_id, slots, region, out):
        lines = [out.text(f"{kit_id}.line{i}", f"• {line}", 7.9, size=28)
                 for i, line in enumerate(slots.lines, 1)]
        group = out.var(f"{kit_id}__lines")
        out.line(f"{group} = VGroup({', '.join(lines)}).arrange(DOWN, aligned_edge=LEFT, buff=0.38)")
        if resolve_icon(slots.icon):
            tile = out.tile(f"{kit_id}.heading", slots.heading, slots.icon,
                            "#245671", width=2.8, height=1.45)
            out.line(f"{tile}.next_to({group}, LEFT, buff=0.55)")


register_kit(KeyPoints())
