"""Plot labelled functions using a restricted arithmetic expression vocabulary."""
import ast
from itertools import combinations
import math
from typing import Annotated, Callable

from pydantic import Field, FiniteFloat, model_validator

from .base import ChildSpec, Kit, KitCue, KitLabel, KitOutline, SlotsModel
from .registry import register_kit


_FUNCTIONS = {name: getattr(math, name) for name in ("sin", "cos", "tan", "exp", "log", "sqrt")}
_CONSTANTS = {"pi": math.pi, "e": math.e}
_BINARY = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
_UNARY = (ast.UAdd, ast.USub)
AxisRange = Annotated[list[FiniteFloat], Field(min_length=3, max_length=3)]


def _arithmetic(expr: str) -> Callable[[float], float]:
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as error:
        raise ValueError("use an arithmetic expression in x such as 2*x") from error

    def allowed(node: ast.AST) -> bool:
        if isinstance(node, ast.Constant):
            return type(node.value) in (int, float) and abs(node.value) <= 1e8
        if isinstance(node, ast.Name):
            return node.id == "x" or node.id in _CONSTANTS
        if isinstance(node, ast.UnaryOp):
            return isinstance(node.op, _UNARY) and allowed(node.operand)
        if isinstance(node, ast.BinOp):
            power_ok = not isinstance(node.op, ast.Pow) or (
                isinstance(node.right, ast.Constant) and type(node.right.value) in (int, float)
                and abs(node.right.value) <= 8
            )
            return power_ok and isinstance(node.op, _BINARY) and allowed(node.left) and allowed(node.right)
        if isinstance(node, ast.Call):
            return (isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS
                    and len(node.args) == 1 and not node.keywords and allowed(node.args[0]))
        return False

    if not allowed(tree.body):
        raise ValueError("use only x, numeric constants, arithmetic, and supported math functions")
    # Keep every intermediate in floating-point arithmetic, including
    # expressions that only contain constants.
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            node.value = float(node.value)
    code = compile(tree, "<plot expression>", "eval")
    namespace = {"__builtins__": {}, **_FUNCTIONS, **_CONSTANTS}

    def evaluate(x: float) -> float:
        try:
            y = float(eval(code, namespace, {"x": float(x)}))
        except (ArithmeticError, TypeError, ValueError) as error:
            raise ValueError("curve is undefined in the chosen x range") from error
        if not math.isfinite(y):
            raise ValueError("curve values must be finite")
        return y

    return evaluate


class Curve(SlotsModel):
    expr: str = Field(min_length=1, max_length=100)
    label: KitLabel


class Mark(SlotsModel):
    x: FiniteFloat
    label: KitLabel


class PlotSlots(SlotsModel):
    x_label: KitLabel
    y_label: KitLabel
    curves: list[Curve] = Field(min_length=1, max_length=2)
    x_range: AxisRange = Field(default_factory=lambda: [0, 5, 1])
    y_range: AxisRange = Field(default_factory=lambda: [0, 5, 1])
    marks: list[Mark] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def check_plot(self):
        for axis, (low, high, step) in (("x", self.x_range), ("y", self.y_range)):
            spans = (high - low) / step if step > 0 else 0
            if max(abs(low), abs(high)) > 1e8 or not 1 <= spans <= 10:
                raise ValueError(f"{axis}_range needs [min, max, step] with 1–10 intervals")
        if len({mark.x for mark in self.marks}) != len(self.marks):
            raise ValueError("mark x values must be distinct")
        xs = _sample_x(self.x_range)
        for index, curve in enumerate(self.curves):
            f = _arithmetic(curve.expr)
            values = [f(x) for x in xs]
            low, high, _ = self.y_range
            margin = max(abs(low), abs(high), 1) * 1e-10
            if any(y < low - margin or y > high + margin for y in values):
                raise ValueError(f"curve {index + 1} needs a y range containing its values")
            if index == 0:
                for mark in self.marks:
                    if not xs[0] <= mark.x <= xs[-1] or not low - margin <= f(mark.x) <= high + margin:
                        raise ValueError("each mark must be on the first curve within both ranges")
        return self


def _sample_x(axis_range: list[float]) -> list[float]:
    low, high, _ = axis_range
    return [low + (high - low) * i / 80 for i in range(81)]


def _ticks(axis_range: list[float]) -> list[float]:
    low, high, step = axis_range
    return [low + i * step for i in range(math.floor((high - low) / step + 1e-10) + 1)]


class Plot(Kit):
    name = "plot"
    use_when = "a quantity increasing, decreasing, or otherwise changing with another"
    Slots = PlotSlots

    def outline(self, kit_id, slots):
        axes = f"{kit_id}.axes"
        outline = KitOutline(items=["axes"])
        outline.children.extend([
            ChildSpec(axes, "axes", "x_range"),
            ChildSpec(f"{kit_id}.x_label", "label", "x_label"),
            ChildSpec(f"{kit_id}.y_label", "label", "y_label"),
        ])
        outline.cues["axes"] = KitCue("Introduce both axes", 0.85, 4.0)
        outline.item_children["axes"] = [child.id for child in outline.children]
        outline.label_target.update({f"{kit_id}.{axis}_label": axes for axis in ("x", "y")})
        curves = []
        for index, curve in enumerate(slots.curves, 1):
            item = f"curve{index}"
            line, label = f"{kit_id}.{item}", f"{kit_id}.{item}.label"
            outline.items.append(item)
            outline.children.extend([ChildSpec(line, "curve", f"curves[{index - 1}].expr"),
                                     ChildSpec(label, "label", f"curves[{index - 1}].label")])
            outline.item_children[item] = [line, label]
            outline.label_target[label] = line
            outline.cues[item] = KitCue(f"Draw {curve.label}", 1.35, 4.5)
            outline.overlap_pairs.append((axes, line))
            curves.append(line)
        outline.overlap_pairs.extend(combinations(curves, 2))
        for index, point in enumerate(slots.marks, 1):
            item = f"mark{index}"
            mark, label = f"{kit_id}.{item}", f"{kit_id}.{item}.label"
            outline.items.append(item)
            outline.children.extend([ChildSpec(mark, "shape", f"marks[{index - 1}].x"),
                                     ChildSpec(label, "label", f"marks[{index - 1}].label")])
            outline.item_children[item] = [mark, label]
            outline.cues[item] = KitCue(f"Read {point.label}", 0.65, 3.2)
            outline.label_target[label] = mark
            outline.overlap_pairs.extend((child, parent) for child in (mark, label)
                                         for parent in [axes, *curves])
        labels = ", ".join(curve.label for curve in slots.curves)
        outline.checks.append((
            f"The graph plots {slots.y_label} against {slots.x_label} and shows {labels}.",
            [axes, *curves],
        ))
        return outline

    def emit(self, kit_id, slots, region, out):
        width = 7.8 if region == "full" else 4.3
        axes = out.object(
            f"{kit_id}.axes", "axes",
            f"Axes(x_range={slots.x_range!r}, y_range={slots.y_range!r}, x_length={width}, "
            "y_length=2.35, tips=False, axis_config={'color': GREY_B, 'include_ticks': False})",
        )
        x_label = out.text(f"{kit_id}.x_label", slots.x_label, width, size=24, kind="label")
        y_label = out.text(f"{kit_id}.y_label", slots.y_label, width, size=24, kind="label")
        for value in _ticks(slots.x_range):
            out.line(f"{axes}.add(Text({format(value, '.4g')!r}, font_size=22).next_to("
                     f"{axes}.x_axis.n2p({value!r}), DOWN, buff=0.12))")
        for value in _ticks(slots.y_range):
            out.line(f"{axes}.add(Text({format(value, '.4g')!r}, font_size=22).next_to("
                     f"{axes}.y_axis.n2p({value!r}), LEFT, buff=0.16))")
        out.line(f"{x_label}.next_to({axes}, DOWN, buff=0.16)")
        out.line(f"{y_label}.next_to({axes}, UP, buff=0.21).align_to({axes}.x_axis, LEFT)")
        legend = []
        for index, curve in enumerate(slots.curves, 1):
            child = f"{kit_id}.curve{index}"
            color = ["TEAL_A", "GOLD_A"][index - 1]
            f = _arithmetic(curve.expr)
            points = [(x, f(x)) for x in _sample_x(slots.x_range)]
            out.object(child, "curve",
                       f"VMobject(color={color}, stroke_width=5).set_points_as_corners("
                       f"[{axes}.c2p(x, y) for x, y in {points!r}])")
            label = out.text(f"{child}.label", curve.label, width * 0.45, size=24, kind="label")
            out.line(f"{label}.set_color({color})")
            legend.append(label)
        out.line(f"VGroup({', '.join(legend)}).arrange(RIGHT, buff=0.35, aligned_edge=UP)"
                 f".next_to({y_label}, RIGHT, buff=0.4)")
        f = _arithmetic(slots.curves[0].expr)
        for index, mark in enumerate(slots.marks, 1):
            child = f"{kit_id}.mark{index}"
            dot = out.object(child, "shape",
                             f"Dot({axes}.c2p({mark.x!r}, {f(mark.x)!r}), radius=0.09, color=WHITE)")
            label = out.text(f"{child}.label", mark.label, 2.05, size=22, kind="label")
            low, high, _ = slots.y_range
            label_dir = "UL" if f(mark.x) < low + (high - low) * 0.65 else "DL"
            out.line(f"{label}.next_to({dot}, {label_dir}, buff=0.18)")


register_kit(Plot())
