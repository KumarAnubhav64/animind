"""A body on an incline with its forces, and the worked solution beside it.

The picture sits on the left and the working on the right, so a solved
mechanics question reads like a board: setup, free-body diagram, one equation
per line, and a boxed answer. Force directions come from the incline angle,
never from the model, so the free-body diagram is always physically right.
"""
from __future__ import annotations

import math
import re
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .base import ChildSpec, Kit, KitCue, KitMotion, KitOutline, SlotsModel
from .registry import register_kit

TexLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
TexLine = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Body = Literal["block", "cylinder", "disc", "sphere", "ring"]
ForceKind = Literal["weight", "normal", "friction_up", "friction_down", "weight_along", "weight_perp"]

ROUND = {"cylinder", "disc", "sphere", "ring"}
FORCE_COLORS = {
    "weight": "GOLD_A", "normal": "TEAL_A", "friction_up": "MAROON_A", "friction_down": "MAROON_A",
    "weight_along": "YELLOW_B", "weight_perp": "YELLOW_B",
}
FORCE_NAMES = {
    "weight": "weight, straight down", "normal": "normal force, perpendicular to the slope",
    "friction_up": "friction, up the slope", "friction_down": "friction, down the slope",
    "weight_along": "weight component along the slope", "weight_perp": "weight component into the slope",
}

# Picture geometry in kit units, before the whole kit is fitted to the frame.
_LEFT, _BOTTOM = -6.2, -1.9
_MAX_BASE, _MAX_RISE = 5.4, 3.5
_RADIUS, _BLOCK = 0.42, 0.78
_ON_SLOPE = 0.36  # where the body sits, as a fraction of the slope from the top
_FORCE = 1.35
# Working panel on the right.
_PANEL_X, _PANEL_TOP, _LINE_GAP, _PANEL_WIDTH = 0.55, 1.85, 0.64, 5.7


class InclineForce(SlotsModel):
    kind: ForceKind
    label: TexLabel  # LaTeX, e.g. "mg", "N", "f", "mg\\sin\\theta"


class InclineSlots(SlotsModel):
    angle_deg: int = Field(ge=10, le=60)
    body: Body = "block"
    body_label: TexLabel | None = None  # LaTeX, e.g. "m = 2\\,\\text{kg}"
    angle_label: TexLabel = "\\theta"
    height_label: TexLabel | None = None  # LaTeX, e.g. "h = 1.2\\,\\text{m}"
    forces: list[InclineForce] = Field(default_factory=list, max_length=6)
    roll: bool = False  # the body moves down the slope (rolling if round) before the forces
    steps: list[TexLine] = Field(default_factory=list, max_length=6)  # one LaTeX equation per line
    answer: TexLine | None = None  # LaTeX, drawn in a box under the steps

    @model_validator(mode="after")
    def check_forces(self):
        kinds = [force.kind for force in self.forces]
        if len(set(kinds)) != len(kinds):
            raise ValueError("draw each kind of force once")
        if {"friction_up", "friction_down"} <= set(kinds):
            raise ValueError("friction acts one way: use friction_up or friction_down")
        return self


def _geometry(angle_deg: int) -> dict:
    theta = math.radians(angle_deg)
    base = min(_MAX_BASE, _MAX_RISE / math.tan(theta))
    rise = base * math.tan(theta)
    top = (_LEFT, _BOTTOM + rise)
    corner = (_LEFT, _BOTTOM)
    foot = (_LEFT + base, _BOTTOM)
    down = (math.cos(theta), -math.sin(theta))  # unit vector down the slope
    normal = (math.sin(theta), math.cos(theta))  # unit vector out of the slope
    return {"theta": theta, "top": top, "corner": corner, "foot": foot, "down": down,
            "normal": normal, "slope_length": math.hypot(base, rise)}


def _point(g: dict, fraction: float, lift: float) -> tuple[float, float]:
    """A point `fraction` of the way down the slope, raised `lift` off its surface."""
    x = g["top"][0] + (g["foot"][0] - g["top"][0]) * fraction + g["normal"][0] * lift
    y = g["top"][1] + (g["foot"][1] - g["top"][1]) * fraction + g["normal"][1] * lift
    return round(x, 4), round(y, 4)


def _lift(body: str) -> float:
    return _RADIUS if body in ROUND else _BLOCK / 2


def _force_vector(g: dict, kind: str) -> tuple[tuple[float, float], tuple[float, float]]:
    """Start point offset (from the body centre) and the arrow vector."""
    theta, (dx, dy), (nx, ny) = g["theta"], g["down"], g["normal"]
    lift = 0.0
    if kind == "weight":
        return (0, 0), (0, -_FORCE)
    if kind == "normal":
        return (0, 0), (nx * _FORCE * math.cos(theta), ny * _FORCE * math.cos(theta))
    if kind == "weight_along":
        return (0, 0), (dx * _FORCE * math.sin(theta), dy * _FORCE * math.sin(theta))
    if kind == "weight_perp":
        return (0, 0), (-nx * _FORCE * math.cos(theta), -ny * _FORCE * math.cos(theta))
    sign = -1 if kind == "friction_up" else 1
    return (-nx, -ny), (sign * dx * 0.95, sign * dy * 0.95)  # from the contact point, along the slope


_TEX_MARKS = set("\\^_={}")
_LONG_CHAIN = 16  # visible symbols beyond which a chain of = is split onto two lines


def _as_tex(label: str) -> str:
    """Plain words ("solid cylinder") become upright text; LaTeX stays as it is."""
    if any(mark in _TEX_MARKS for mark in label) or " " not in label.strip():
        return label
    return f"\\text{{{label.strip()}}}"


def _top_level_equals(tex: str) -> list[int]:
    depth, found = 0, []
    for index, char in enumerate(tex):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        elif char == "=" and depth == 0:
            found.append(index)
    return found


def _visible_length(tex: str) -> int:
    """Roughly how many symbols a line shows: commands count as one, spacing as none."""
    tex = re.sub(r"\\(cdot|,|;|!|quad|qquad|text|mathrm|left|right|tfrac|dfrac|frac)", "", tex)
    tex = re.sub(r"\\[a-zA-Z]+", "x", tex)
    return len(re.sub(r"[{}\s^_]", "", tex))


def readable(tex: str) -> str:
    """A fraction under a root is unreadable in text style; draw it full size."""
    return tex.replace("\\sqrt{\\tfrac", "\\sqrt{\\frac")


def rows(tex: str) -> float:
    """Panel rows a step takes: one per line, half more for a line with a full-size
    fraction (a root over a fraction is twice as tall as plain text)."""
    return sum(1.5 if "\\frac" in part else 1.0 for part in split_chain(readable(tex)))


def split_chain(tex: str) -> list[str]:
    """"v = A = B = 4" that is too long becomes ["v = A", "= B = 4"]."""
    cuts = _top_level_equals(tex)
    if _visible_length(tex) <= _LONG_CHAIN or len(cuts) < 2:
        return [tex]
    head, tail = tex[:cuts[1]].strip(), tex[cuts[1]:].strip()
    return [head, tail]


def _free_direction(g: dict, kinds: list[str]) -> tuple[float, float]:
    """The direction from the body centre farthest from every force arrow and
    out of the slope, so the body's label never sits on an arrow."""
    used = []
    for kind in kinds:
        (ox, oy), (vx, vy) = _force_vector(g, kind)
        ex, ey = ox * _RADIUS + vx, oy * _RADIUS + vy
        used.append(math.atan2(ey, ex))
    nx, ny = g["normal"]
    best, best_score = (nx, ny), -1.0
    for step in range(24):
        angle = step * math.pi / 12
        dx, dy = math.cos(angle), math.sin(angle)
        if dx * nx + dy * ny < 0.25:  # would sit on the incline itself
            continue
        gap = min((abs(math.remainder(angle - other, 2 * math.pi)) for other in used), default=math.pi)
        if gap > best_score + 1e-9:
            best, best_score = (dx, dy), gap
    return best


class Incline(Kit):
    name = "incline"
    use_when = ("a body (block, cylinder, disc, sphere or ring) on an inclined plane: its forces, "
                "rolling or sliding down, with the worked equations and answer beside it")
    Slots = InclineSlots

    def outline(self, kit_id, slots):
        k = kit_id
        outline = KitOutline(items=["setup"])
        setup = [ChildSpec(f"{k}.slope", "shape", "angle_deg"),
                 ChildSpec(f"{k}.angle", "decor", "angle_label"),
                 ChildSpec(f"{k}.angle.label", "label", "angle_label"),
                 ChildSpec(f"{k}.body", "shape", "body")]
        outline.label_target[f"{k}.angle.label"] = f"{k}.angle"
        if slots.body_label:
            setup.append(ChildSpec(f"{k}.body.label", "label", "body_label"))
            outline.label_target[f"{k}.body.label"] = f"{k}.body"
        if slots.height_label:
            setup += [ChildSpec(f"{k}.height", "decor", "height_label"),
                      ChildSpec(f"{k}.height.label", "label", "height_label")]
            outline.label_target[f"{k}.height.label"] = f"{k}.height"
        outline.children += setup
        outline.item_children["setup"] = [c.id for c in setup]
        outline.cues["setup"] = KitCue("Set up the incline and the body", 1.4, 2.0)
        picture = [c.id for c in setup]
        outline.overlap_pairs.extend((a, b) for i, a in enumerate(picture) for b in picture[i + 1:])

        if slots.roll:
            note = f"{k}.roll.note"
            outline.items.append("roll")
            outline.children.append(ChildSpec(note, "text", "roll"))
            outline.item_children["roll"] = [note]
            how = "Roll it down the slope" if slots.body in ROUND else "Slide it down the slope"
            outline.cues["roll"] = KitCue(how, 3.4, 1.0)
            outline.motions["roll"] = KitMotion(tuple(self._roll_lines(k, slots)))
            outline.overlap_pairs.extend((note, other) for other in picture)

        arrows = []
        for index, force in enumerate(slots.forces, 1):
            item, arrow = f"force{index}", f"{k}.force{index}"
            label = f"{arrow}.label"
            path = f"forces[{index - 1}]"
            outline.items.append(item)
            outline.children += [ChildSpec(arrow, "connector", path), ChildSpec(label, "label", f"{path}.label")]
            outline.item_children[item] = [arrow, label]
            outline.label_target[label] = arrow
            outline.cues[item] = KitCue(f"Draw the {FORCE_NAMES[force.kind]}", 0.9, 1.6)
            # Arrows start on the body by design and fan out from its centre.
            outline.overlap_pairs.extend((arrow, other) for other in [*picture, *arrows])
            outline.overlap_pairs.extend((label, other) for other in picture if other.endswith((".body", ".slope")))
            arrows.append(arrow)

        for index, _ in enumerate(slots.steps, 1):
            item, line = f"step{index}", f"{k}.step{index}"
            outline.items.append(item)
            outline.children.append(ChildSpec(line, "equation", f"steps[{index - 1}]"))
            outline.item_children[item] = [line]
            outline.cues[item] = KitCue(f"Write step {index}", 1.0, 2.2)
        if slots.answer:
            answer, box = f"{k}.answer", f"{k}.answer.box"
            outline.items.append("answer")
            outline.children += [ChildSpec(answer, "equation", "answer"), ChildSpec(box, "decor", "answer")]
            outline.item_children["answer"] = [answer, box]
            outline.cues["answer"] = KitCue("Box the answer", 1.0, 2.5)
            outline.overlap_pairs.append((answer, box))

        forces = ", ".join(FORCE_NAMES[force.kind] for force in slots.forces)
        claim = f"A {slots.body} rests on an incline at {slots.angle_deg} degrees"
        if forces:
            claim += f", with arrows for: {forces}"
        outline.checks.append((claim + ".", [f"{k}.slope", f"{k}.body", *arrows]))
        return outline

    def emit(self, kit_id, slots, region, out):
        k = kit_id
        g = _geometry(slots.angle_deg)
        top, corner, foot = g["top"], g["corner"], g["foot"]
        out.object(f"{k}.slope", "shape",
                   f"Polygon([{top[0]}, {top[1]}, 0], [{corner[0]}, {corner[1]}, 0], [{foot[0]}, {foot[1]}, 0], "
                   "color=GREY_B, stroke_width=3, fill_color='#3A3A3A', fill_opacity=0.9)")
        arc = out.object(f"{k}.angle", "decor",
                         f"Arc(radius=0.75, start_angle=PI - {g['theta']!r}, angle={g['theta']!r}, "
                         f"color=GREY_A, stroke_width=3).shift([{foot[0]}, {foot[1]}, 0])")
        angle_label = out.object(f"{k}.angle.label", "label",
                                 f"MathTex({slots.angle_label!r}, font_size=34)")
        out.line(f"{angle_label}.move_to([{foot[0]}, {foot[1]}, 0] + 1.15 * np.array("
                 f"[-np.cos({g['theta'] / 2!r}), np.sin({g['theta'] / 2!r}), 0]))")

        cx, cy = _point(g, _ON_SLOPE, _lift(slots.body))
        body = out.object(f"{k}.body", "shape", self._body(slots.body, g["theta"]))
        out.line(f"{body}.move_to([{cx}, {cy}, 0]).set_z_index(2)")
        if slots.body_label:
            label = out.object(f"{k}.body.label", "label",
                               f"MathTex({_as_tex(slots.body_label)!r}, font_size=30)")
            ux, uy = _free_direction(g, [force.kind for force in slots.forces])
            reach = _lift(slots.body) + 0.22
            # push the label out by half its own extent along the direction, so a long
            # label clears the body instead of overlapping it
            out.line(f"{label}.move_to([{cx + ux * reach:.4f}, {cy + uy * reach:.4f}, 0] + "
                     f"np.array([{ux:.4f}, {uy:.4f}, 0]) * 0.5 * ({abs(ux):.4f} * {label}.width + "
                     f"{abs(uy):.4f} * {label}.height))")
        if slots.height_label:
            x = corner[0] - 0.32
            out.object(f"{k}.height", "decor",
                       f"DoubleArrow([{x}, {corner[1]}, 0], [{x}, {top[1]}, 0], buff=0, stroke_width=2.5, "
                       "color=GREY_A, tip_length=0.16)")
            height = out.object(f"{k}.height.label", "label", f"MathTex({slots.height_label!r}, font_size=30)")
            out.line(f"{height}.next_to({out.var(f'{k}.height')}, LEFT, buff=0.15)")

        if slots.roll:
            note = out.text(f"{k}.roll.note", "rolls without slipping" if slots.body in ROUND
                            else "slides down", 3.4, size=22, kind="text")
            out.line(f"{note}.move_to([{(corner[0] + foot[0]) / 2}, {corner[1] - 0.4}, 0])")

        for index, force in enumerate(slots.forces, 1):
            arrow_id = f"{k}.force{index}"
            (ox, oy), (vx, vy) = _force_vector(g, force.kind)
            start = (cx + ox * _lift(slots.body), cy + oy * _lift(slots.body))
            end = (start[0] + vx, start[1] + vy)
            arrow = out.object(arrow_id, "connector",
                               f"Arrow([{start[0]:.4f}, {start[1]:.4f}, 0], [{end[0]:.4f}, {end[1]:.4f}, 0], "
                               f"buff=0, stroke_width=5, tip_length=0.2, color={FORCE_COLORS[force.kind]})"
                               ".set_z_index(3)")
            label = out.object(f"{arrow_id}.label", "label",
                               f"MathTex({force.label!r}, font_size=30, color={FORCE_COLORS[force.kind]})")
            length = math.hypot(vx, vy) or 1
            out.line(f"{label}.move_to({arrow}.get_end() + np.array([{vx / length * 0.38:.4f}, "
                     f"{vy / length * 0.38:.4f}, 0]))")

        y = _PANEL_TOP
        for index, step in enumerate(slots.steps, 1):
            step = readable(step)
            parts = split_chain(step)
            units = rows(step)
            if len(parts) == 1:
                line = out.object(f"{k}.step{index}", "equation", f"MathTex({step!r}, font_size=38)")
            else:  # a long chain of equalities reads better as two lines
                pieces = ", ".join(f"MathTex({part!r}, font_size=38)" for part in parts)
                line = out.object(f"{k}.step{index}", "equation",
                                  f"VGroup({pieces}).arrange(DOWN, aligned_edge=LEFT, buff=0.16)")
                out.line(f"{line}[1].shift(RIGHT * 0.5)")
            out.line(f"_fit({line}, {_PANEL_WIDTH}, {0.56 + (units - 1) * _LINE_GAP:.3f})")
            out.line(f"{line}.move_to([{_PANEL_X}, {y - (units - 1) * _LINE_GAP / 2:.4f}, 0], "
                     "aligned_edge=LEFT)")
            y -= _LINE_GAP * units
        if slots.answer:
            answer = out.object(f"{k}.answer", "equation", f"MathTex({slots.answer!r}, font_size=42, color=GOLD_A)")
            out.line(f"_fit({answer}, {_PANEL_WIDTH - 0.4}, 0.62)")
            out.line(f"{answer}.move_to([{_PANEL_X + 0.2}, {y - 0.25}, 0], aligned_edge=LEFT)")
            out.object(f"{k}.answer.box", "decor",
                       f"SurroundingRectangle({answer}, color=GOLD_A, buff=0.16, corner_radius=0.08)")

    @staticmethod
    def _body(body: str, theta: float) -> str:
        if body == "block":
            return (f"Square(side_length={_BLOCK}, color='#56C2DA', fill_color='#2E6F80', fill_opacity=0.95)"
                    f".rotate(-{theta!r})")
        fill = {"cylinder": "'#8E3B46'", "disc": "'#8E3B46'", "sphere": "'#6A4C93'", "ring": "BLACK"}[body]
        opacity = 0.0 if body == "ring" else 0.95
        stroke = 9 if body == "ring" else 3
        return (f"VGroup(Circle(radius={_RADIUS}, color='#F08A7E', stroke_width={stroke}, fill_color={fill}, "
                f"fill_opacity={opacity}), Line(ORIGIN, UP * {_RADIUS}, color=WHITE, stroke_width=3), "
                "Dot(radius=0.04, color=WHITE))")

    def _roll_lines(self, k, slots):
        from app.pipeline.spec_compiler import _var

        g = _geometry(slots.angle_deg)
        travel = g["slope_length"] * (0.92 - 0.06)
        (dx, dy) = g["down"]
        lift = _lift(slots.body)
        start = _point(g, 0.06, lift)
        body, note = _var(f"{k}.body"), _var(f"{k}.roll.note")
        spin = -travel / _RADIUS if slots.body in ROUND else 0.0
        seconds = 2.6
        # A copy rolls from the top to the foot while the original stays put for
        # the free-body diagram. Distance grows as t^2: constant acceleration.
        return [
            (f"self.play(FadeIn({note}), run_time=0.5)", 0.5),
            (f"_roller = {body}.copy().move_to([{start[0]}, {start[1]}, 0]).set_opacity(0.85)", 0.0),
            ("_roller.save_state()", 0.0),
            (f"def _roll(m, a):\n            m.restore()\n            m.rotate({spin!r} * a * a)\n"
             f"            m.shift(np.array([{dx * travel:.4f}, {dy * travel:.4f}, 0]) * a * a)", 0.0),
            (f"self.play(UpdateFromAlphaFunc(_roller, _roll), rate_func=linear, run_time={seconds})", seconds),
            ("self.play(FadeOut(_roller), run_time=0.4)", 0.4),
        ]


register_kit(Incline())
