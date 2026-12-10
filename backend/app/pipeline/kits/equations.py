"""A sequence of typeset equations with focused, measured camera shots."""

from app.schemas.equation import EquationShots, shot_camera

from .base import ChildSpec, Kit, KitCue, KitOutline, SlotsModel
from .registry import register_kit


class EquationSlots(SlotsModel):
    shots: EquationShots


class Equations(Kit):
    name = "equations"
    use_when = "show a worked derivation, preserving related terms between equations"
    Slots = EquationSlots

    def outline(self, kit_id, slots):
        outline = KitOutline()
        for index, shot in enumerate(slots.shots, 1):
            item = f"step{index}"
            equation, caption = f"{kit_id}.{item}", f"{kit_id}.{item}.caption"
            outline.items.append(item)
            outline.children.extend([ChildSpec(equation, "equation", f"shots[{index - 1}].terms"),
                                     ChildSpec(caption, "text", f"shots[{index - 1}].caption")])
            outline.item_children[item] = [equation, caption]
            outline.cues[item] = KitCue(shot.caption, 1.15, 3.0)
            outline.equation_cameras[item] = shot_camera(shot)
        return outline

    def emit(self, kit_id, slots, region, out):
        for index, shot in enumerate(slots.shots, 1):
            item = f"{kit_id}.step{index}"
            x = {"wide": 0, "close_up": -1.6, "pan": 1.7}[shot_camera(shot)]
            equation = out.object(item, "equation", f"MathTex(*{shot.terms!r}, font_size=58)")
            if shot.emphasis and shot.emphasis <= len(shot.terms):
                out.line(f"{equation}[{shot.emphasis - 1}].set_color(TEAL_A)")
            out.line(f"_fit({equation}, 6.4, 1.55)")
            out.line(f"{equation}.move_to([{x}, 0.45, 0])")
            caption = out.text(f"{item}.caption", shot.caption, 5.6, size=26)
            out.line(f"{caption}.next_to({equation}, DOWN, buff=0.4)")


register_kit(Equations())
