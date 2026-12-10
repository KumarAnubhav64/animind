"""A labelled body and scaled force vectors."""
from typing import Literal

from pydantic import Field, model_validator

from .base import ChildSpec, Kit, KitCue, KitLabel, KitOutline, SlotsModel, add_tile
from .labelled_diagram import Centre
from .registry import register_kit


class Force(SlotsModel):
    label: KitLabel
    direction: Literal["up", "down", "left", "right"]
    magnitude: Literal[1, 2, 3] = 2


class ForceSlots(SlotsModel):
    body: Centre
    forces: list[Force] = Field(min_length=1, max_length=4)
    ground: bool = False
    fluid: KitLabel | None = None

    @model_validator(mode="after")
    def check_directions(self):
        if len({force.direction for force in self.forces}) != len(self.forces):
            raise ValueError("use at most one force in each direction")
        return self


class ForceDiagram(Kit):
    name = "force_diagram"
    use_when = "forces acting on one body, with direction and relative magnitude"
    Slots = ForceSlots

    def outline(self, kit_id, slots):
        body = f"{kit_id}.body"
        outline = KitOutline(items=["body"])
        outline.cues["body"] = KitCue(f"Introduce {slots.body.label}", 0.85, 4.0)
        add_tile(outline, body, "body", slots.body.icon)
        if slots.ground:
            outline.children.append(ChildSpec(f"{kit_id}.ground", "decor", "ground"))
        if slots.fluid:
            surface, label = f"{kit_id}.fluid", f"{kit_id}.fluid.label"
            outline.children.extend([ChildSpec(surface, "shape", "fluid"),
                                     ChildSpec(label, "label", "fluid")])
            outline.label_target[label] = surface
            outline.overlap_pairs.extend(
                (surface, child.id) for child in outline.children if child.id not in {surface, label}
            )
        outline.item_children["body"] = [child.id for child in outline.children]

        force_ids = []
        for index, force in enumerate(slots.forces, 1):
            item = f"force{index}"
            arrow = f"{kit_id}.{item}"
            label = f"{arrow}.label"
            path = f"forces[{index - 1}]"
            outline.items.append(item)
            outline.children.extend([ChildSpec(arrow, "connector", path),
                                     ChildSpec(label, "label", f"{path}.label")])
            outline.item_children[item] = [arrow, label]
            outline.cues[item] = KitCue(f"Show {force.label} acting {force.direction}", 1.1, 4.5)
            outline.connector_ends[arrow] = (body, label)
            if slots.fluid:
                outline.overlap_pairs.extend((f"{kit_id}.fluid", child) for child in (arrow, label))
            force_ids.append(arrow)
        vectors = ", ".join(
            f"{force.label} ({force.direction}, relative magnitude {force.magnitude})"
            for force in slots.forces
        )
        outline.checks.append((f"Forces on {slots.body.label}: {vectors}.", [body, *force_ids]))
        return outline

    def emit(self, kit_id, slots, region, out):
        body = out.tile(f"{kit_id}.body", slots.body.label, slots.body.icon,
                        "#265A58", width=2.8, height=0.78, compact=True)
        if slots.fluid:
            fluid = out.object(
                f"{kit_id}.fluid", "shape",
                f"Rectangle(width=7.6, height=1.28, color='#4B8CB5', stroke_width=1, "
                f"fill_opacity=0.22).next_to({body}.get_center(), DOWN, buff=0).set_z_index(-2)",
            )
            label = out.text(f"{kit_id}.fluid.label", slots.fluid, 2.1, kind="label")
            out.line(f"{label}.move_to({fluid}.get_corner(DL), aligned_edge=DL)"
                     ".shift(0.21 * (UP + RIGHT)).set_z_index(-1)")
        if slots.ground:
            out.object(
                f"{kit_id}.ground", "decor",
                f"Line({body}.get_bottom() + DOWN * 0.17 + LEFT * 2.1, "
                f"{body}.get_bottom() + DOWN * 0.17 + RIGHT * 2.1, color=GREY_B)",
            )
        for index, force in enumerate(slots.forces, 1):
            child = f"{kit_id}.force{index}"
            direction = force.direction.upper()
            anchor = f"{body}.get_edge_center({direction})"
            color = {"up": "TEAL_A", "down": "GOLD_A", "left": "BLUE_A", "right": "PINK"}[force.direction]
            arrow = out.object(
                child, "connector",
                f"Arrow({anchor}, {anchor} + {0.49 * force.magnitude:.2f} * {direction}, "
                f"buff=0, stroke_width=5, color={color})",
            )
            label = out.text(f"{child}.label", force.label, 2.25, size=26, kind="label")
            label_direction = "RIGHT" if force.direction in {"up", "down"} else direction
            out.line(f"{label}.next_to({arrow}.get_end(), {label_direction}, buff=0.22)")


register_kit(ForceDiagram())
