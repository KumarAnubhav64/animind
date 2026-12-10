"""A coordinate vector with explicit endpoints and an optional component triangle."""
from math import hypot
from typing import Annotated

from pydantic import Field, model_validator

from .base import ChildSpec, Kit, KitCue, KitOutline, SlotsModel
from .registry import register_kit

Component = Annotated[int, Field(strict=True, ge=-12, le=12)]


class VectorSlots(SlotsModel):
    x: Component
    y: Component

    @model_validator(mode="after")
    def check_nonzero(self):
        if not self.x and not self.y:
            raise ValueError("use a nonzero vector to show its direction")
        return self


class Vector(Kit):
    name = "vector"
    use_when = "explain direction, components, or magnitude of a nonzero coordinate vector"
    Slots = VectorSlots

    def outline(self, kit_id, slots):
        outline = KitOutline()
        items = [
            ("axes", [("axes", "axes", "x"), ("x_axis", "label", "x"),
                      ("y_axis", "label", "y"), ("origin", "decor", "x"),
                      ("origin_label", "label", "x")],
             KitCue("Start at the origin", 0.8, 3.0)),
            ("vector", [("arrow", "connector", "x"), ("coordinate", "label", "y")],
             KitCue(f"Draw the vector to ({slots.x}, {slots.y})", 1.15, 4.0)),
            ("components", [("movement", "text", "x")],
             KitCue("Break the arrow into components", 0.8, 4.0)),
            ("length", [("magnitude", "text", "y")],
             KitCue("Show the length of the arrow", 0.8, 4.0)),
        ]
        if slots.x and slots.y:
            items[2][1].extend([("horizontal", "decor", "x"), ("vertical", "decor", "y")])
        for item, parts, cue in items:
            children = [ChildSpec(f"{kit_id}.{name}", kind, path) for name, kind, path in parts]
            outline.items.append(item)
            outline.children.extend(children)
            outline.item_children[item] = [child.id for child in children]
            outline.cues[item] = cue
        for label, target in [("x_axis", "axes"), ("y_axis", "axes"), ("origin_label", "origin"),
                              ("coordinate", "arrow")]:
            outline.label_target[f"{kit_id}.{label}"] = f"{kit_id}.{target}"
        outline.overlap_pairs.extend((f"{kit_id}.axes", f"{kit_id}.{part}")
                                     for part in ("arrow", "origin", "origin_label"))
        outline.overlap_pairs.append((f"{kit_id}.arrow", f"{kit_id}.origin"))
        outline.coordinate_vectors[f"{kit_id}.arrow"] = (f"{kit_id}.axes", slots.x, slots.y)
        outline.checks.append((
            f"The arrow starts at the origin and points to ({slots.x}, {slots.y}). "
            "The panel shows its horizontal and vertical components and the arrow's length.",
            [f"{kit_id}.arrow", f"{kit_id}.coordinate", f"{kit_id}.magnitude"],
        ))
        return outline

    def emit(self, kit_id, slots, region, out):
        x, y = slots.x, slots.y
        margin = max(abs(x), abs(y), 1) * 0.24
        x_min, x_max = min(0, x) - margin, max(0, x) + margin
        y_min, y_max = min(0, y) - margin, max(0, y) + margin
        unit = min(4.8 / (x_max - x_min), 3.35 / (y_max - y_min))
        axes = out.object(
            f"{kit_id}.axes", "axes",
            f"Axes(x_range={[x_min, x_max, 1]!r}, y_range={[y_min, y_max, 1]!r}, "
            f"x_length={(x_max - x_min) * unit!r}, y_length={(y_max - y_min) * unit!r}, "
            "tips=False, axis_config={'color': GREY_B, 'include_ticks': False}).move_to(2.6 * LEFT)",
        )
        origin, end = f"{axes}.c2p(0, 0)", f"{axes}.c2p({x}, {y})"
        zero = out.object(f"{kit_id}.origin", "decor", f"Dot({origin}, radius=0.055, color=WHITE).set_z_index(3)")
        for suffix, label, anchor, side in [
            ("x_axis", "x", f"{axes}.x_axis.get_end()", "RIGHT"),
            ("y_axis", "y", f"{axes}.y_axis.get_end()", "UP"),
            ("origin_label", "0", zero, "DL"),
        ]:
            label_var = out.text(f"{kit_id}.{suffix}", label, 0.8, size=25, kind="label")
            out.line(f"{label_var}.next_to({anchor}, {side}, buff=0.15)")
        out.object(
            f"{kit_id}.arrow", "connector",
            f"Arrow({origin}, {end}, buff=0, color=TEAL_A, stroke_width=6, "
            "tip_length=0.28, max_tip_length_to_length_ratio=0.27).set_z_index(2)",
        )
        if x and y:
            corner = f"{axes}.c2p({x}, 0)"
            for name, start, finish in [("horizontal", origin, corner), ("vertical", corner, end)]:
                out.object(f"{kit_id}.{name}", "decor",
                           f"DashedLine({start}, {finish}, color=GOLD_A, stroke_width=3)")
        x_direction = "right" if x > 0 else "left"
        y_direction = "up" if y > 0 else "down"
        movement = ", ".join(
            f"{abs(component)} {direction}"
            for component, direction in ((x, x_direction), (y, y_direction)) if component
        )
        squared = x * x + y * y
        length = hypot(x, y)
        value = f"√{squared}" if not length.is_integer() else f"{length:g}"
        panel = [
            ("coordinate", f"v = ({x}, {y})", 36, 0.95, "label"),
            ("movement", movement, 27, 0.0, "text"),
            ("magnitude", f"√({abs(x)}² + {abs(y)}²) = {value}", 29, -0.95, "text"),
        ]
        for suffix, text, size, height, kind in panel:
            label = out.text(f"{kit_id}.{suffix}", text, 4.4, size=size, kind=kind)
            out.line(f"{label}.move_to([3.15, {height}, 0])")


register_kit(Vector())
