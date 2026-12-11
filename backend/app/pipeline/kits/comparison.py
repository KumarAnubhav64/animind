"""Side-by-side labelled columns."""
from pydantic import Field

from .base import ChildSpec, IconName, Kit, KitCue, KitLabel, KitNote, KitOutline, SlotsModel, add_tile
from .registry import register_kit


class Column(SlotsModel):
    title: KitLabel
    icon: IconName = None
    points: list[KitNote] = Field(min_length=1, max_length=3)


class ComparisonSlots(SlotsModel):
    left: Column
    right: Column
    verdict: KitNote | None = None


class Comparison(Kit):
    name = "comparison"
    use_when = "two things side by side"
    Slots = ComparisonSlots

    def outline(self, kit_id, slots):
        outline = KitOutline(items=["left", "right"])
        for side in outline.items:
            column = getattr(slots, side)
            outline.cues[side] = KitCue(f"Explain {column.title}", 0.85, 5.0)
            child = f"{kit_id}.{side}"
            start = len(outline.children)
            add_tile(outline, child, side, column.icon, "title")
            outline.children.extend(
                ChildSpec(f"{child}.point{i + 1}", "text", f"{side}.points[{i}]")
                for i in range(len(column.points))
            )
            outline.item_children[side] = [part.id for part in outline.children[start:]]
        divider = f"{kit_id}.divider"
        outline.children.append(ChildSpec(divider, "decor", "right"))
        outline.item_children["right"].append(divider)
        if slots.verdict:
            verdict = f"{kit_id}.verdict"
            outline.items.append("verdict")
            outline.children.append(ChildSpec(verdict, "text", "verdict"))
            outline.item_children["verdict"] = [verdict]
            outline.cues["verdict"] = KitCue("Hold on the takeaway", 0.75, 4.0)
        outline.checks.append((
            f"{slots.left.title} and {slots.right.title} are compared side by side.",
            [f"{kit_id}.left", f"{kit_id}.right"],
        ))
        return outline

    def emit(self, kit_id, slots, region, out):
        column_width = 4.7 if region == "full" else 2.45
        columns = []
        for side, color in [("left", "#245671"), ("right", "#704963")]:
            col = getattr(slots, side)
            child = f"{kit_id}.{side}"
            tile = out.tile(child, col.title, col.icon, color, width=column_width,
                            height=0.75, compact=True)
            points = [out.text(f"{child}.point{i}", f"• {point}", column_width - 0.15)
                      for i, point in enumerate(col.points, 1)]
            group = out.var(f"{child}__column")
            out.line(f"{group} = VGroup({', '.join(points)}).arrange(DOWN, aligned_edge=LEFT, buff=0.23)")
            out.line(f"{group}.next_to({tile}, DOWN, buff=0.27, aligned_edge=LEFT)")
            columns.append(f"VGroup({tile}, {group})")
        both = out.var(f"{kit_id}__columns")
        out.line(f"{both} = VGroup({', '.join(columns)}).arrange(RIGHT, buff=0.65, aligned_edge=UP)")
        out.object(f"{kit_id}.divider", "decor",
                   f"Line({both}.get_top() + 0.02 * DOWN, {both}.get_bottom(), color=GREY_D)")
        if slots.verdict:
            verdict = out.text(f"{kit_id}.verdict", slots.verdict, 2 * column_width, size=24)
            out.line(f"{verdict}.next_to({both}, DOWN, buff=0.32)")


register_kit(Comparison())
