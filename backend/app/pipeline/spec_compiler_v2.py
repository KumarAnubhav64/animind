"""SceneSpecV2 -> Manim code compiler (Quality v2 pipeline).

Same house style as the v1 `SpecCompiler`, with three differences (design
5.2 / 5.8):

- **v2 vocabulary:** sized `rect`, `line` / `polyline` / `polygon` from
  points, fills, `add_group` (optionally boxed as a container), connectors
  bound to anchors that follow their endpoints, labels with a relation.
- **Exact placement:** the spec is authoritative. An object with `at` lands
  exactly there; sized shapes keep their `width`/`height`. There is no
  grow-to-fill, no free-space nudging and no `_keep_in_frame` clamping (the
  layout gate reports out-of-frame instead). Region placement without `at`
  resolves once to the region centre plus the usual slot offset. Only text
  and equations keep the `_fit` guard so they stay inside the content band.
- **Tags:** every spec object is tagged with `_tag(var, id, kind)` and each
  beat starts with `self.spec_beat = i` (see `TAG_HELPER_SOURCE`).
"""

import logging

from app.pipeline.kits.emitter import KIT_HELPERS_SOURCE, KitEmitter
from app.pipeline.kits.registry import icon_issues, parse_slots
from app.pipeline.renderer import LAYOUT_HELPERS_SOURCE
from app.pipeline.spec_compiler import (
    ASSETS_DIR,
    DIRECTIONS,
    TAG_HELPER_SOURCE,
    SpecCompiler,
    _arrow_rotation,
    _clean,
    _color,
    _literal,
    _safe_expr,
    _shape_constructor,
    _var,
    _wrapped_text,
)
from app.schemas.spec import V2_POINT_SHAPES, SceneSpec, SceneSpecV2, SpecActionV2

# Runtime facing-side port for connectors without an explicit anchor: the same
# rule `link()` uses (dominant axis between the two centres).
FACE_HELPER_SOURCE = (
    "def _face(m, other):\n"
    "    ca, cb = m.get_center(), other.get_center()\n"
    "    if abs(cb[0] - ca[0]) >= abs(cb[1] - ca[1]):\n"
    "        return m.get_edge_center(RIGHT if cb[0] > ca[0] else LEFT)\n"
    "    return m.get_edge_center(UP if cb[1] > ca[1] else DOWN)\n\n\n"
)

_ANCHOR_GETTERS = {
    "top": "get_top()", "bottom": "get_bottom()", "left": "get_left()",
    "right": "get_right()", "center": "get_center()",
}
_CONNECTOR_CLASSES = {"arrow": "Arrow", "line": "Line", "double": "DoubleArrow"}
_RELATION_DIRS = {"above": "UP", "below": "DOWN", "left": "LEFT", "right": "RIGHT"}

logger = logging.getLogger(__name__)

DEFAULT_FILL_OPACITY = 0.85
# `_fit` limits for text/equations placed with an explicit `at`: the content
# band is 13.5 x 4.7 (x in [-6.75, 6.75], y in [-2.5, 2.2]).
_TEXT_AT_LIMITS = (11.0, 4.5)


def _pt(x: float, y: float) -> str:
    return f"[{x:.2f}, {y:.2f}, 0]"


class SpecCompilerV2(SpecCompiler):
    def __init__(self, spec: SceneSpec, target_duration: float | None = None):
        if not isinstance(spec, SceneSpecV2):
            spec = SceneSpecV2.model_validate(spec.model_dump(by_alias=True))
        super().__init__(spec, target_duration, tags=True)
        self.kit_reveals = {}
        self.uses_motion_camera = False
        self.group_members: dict[str, list[str]] = {}  # group id -> member ids

    def _all_targets(self) -> list[str]:
        # A member of a live group is reached through the group; listing it
        # too would animate it twice (e.g. a pulse would scale it twice).
        members = {
            c for gid, kids in self.group_members.items() if gid in self.known for c in kids
        }
        return [t for t in sorted(self.known) if t not in members]

    # ---------------------------------------------------------------- helpers

    def _op_table(self) -> dict:
        ops = super()._op_table()
        ops["add_group"] = self.op_add_group
        ops.update(use_kit=self.op_use_kit, reveal=self.op_reveal, focus=self.op_focus)
        return ops

    def _prelude(self) -> str:
        prelude = LAYOUT_HELPERS_SOURCE + TAG_HELPER_SOURCE + "\n\n" + FACE_HELPER_SOURCE
        return prelude + KIT_HELPERS_SOURCE if self.kit_reveals else prelude

    def _xy(self, a: SpecActionV2) -> tuple[float, float]:
        """Exact position: `at` as given, else the region slot (resolved once)."""
        if a.at and len(a.at) >= 2:
            return float(a.at[0]), float(a.at[1])
        return self._slot_position(a.region or "center")

    def _place(self, var: str, a: SpecActionV2) -> tuple[float, float]:
        x, y = self._xy(a)
        self.emit(f"{var}.move_to({_pt(x, y)})")
        return x, y

    def _register(self, a: SpecActionV2, x: float, y: float, region: str | None = None):
        self.boxes[a.id] = (x, y)
        self.regions[a.id] = (region or a.region or "center").lower()
        self.known.add(a.id)

    def _size(self, var: str, a: SpecActionV2):
        """Honour an explicit width/height on a non-rect object."""
        w = a.width if a.width and a.width > 0 else None
        h = a.height if a.height and a.height > 0 else None
        if w and h:
            self.emit(f"{var}.stretch_to_fit_width({w:.2f})")
            self.emit(f"{var}.stretch_to_fit_height({h:.2f})")
        elif w:
            self.emit(f"{var}.scale_to_fit_width({w:.2f})")
        elif h:
            self.emit(f"{var}.scale_to_fit_height({h:.2f})")

    def _fill(self, var: str, a: SpecActionV2, stroke_color: str):
        if a.fill is None and a.fill_opacity is None:
            return
        opacity = a.fill_opacity if a.fill_opacity is not None else DEFAULT_FILL_OPACITY
        opacity = min(max(opacity, 0.0), 1.0)
        self.emit(f"{var}.set_fill({_color(a.fill, stroke_color)}, opacity={opacity:.2f})")

    def _text_limits(self, a: SpecActionV2) -> tuple[float, float]:
        if a.at and len(a.at) >= 2:
            max_w, max_h = _TEXT_AT_LIMITS
        else:
            max_w, max_h = self._region_limits(a.region)
        if a.width and a.width > 0:
            max_w = a.width
        if a.height and a.height > 0:
            max_h = a.height
        return max_w, max_h

    def _add_text_like(self, a: SpecActionV2, constructor: str, kind: str):
        var = _var(a.id)
        self._replace_existing(a.id)
        self.emit(f"{var} = {constructor}")
        self._tag(var, a.id, kind)
        max_w, max_h = self._text_limits(a)
        self.emit(f"_fit({var}, {max_w:.2f}, {max_h:.2f})")
        x, y = self._place(var, a)
        self._register(a, x, y)
        self.visual_count += 1
        self._anim_line(a, var)

    # ---------------------------------------------------------------- ops

    def op_use_kit(self, a: SpecActionV2):
        if not a.id:
            raise ValueError("use_kit requires an id")
        parsed = parse_slots(a, check_icons=False)
        if isinstance(parsed, list):
            raise ValueError("; ".join(parsed))
        kit, slots = parsed
        for issue in icon_issues(slots):
            logger.warning("kit %s: %s", a.id, issue)
        region_ref = (a.region or "full").strip().lower()
        if self.spec.layout:
            region_ref = next((r.area for r in self.spec.layout.regions
                               if r.name.strip().lower() == region_ref), region_ref)
        region = region_ref if region_ref in {"left", "right"} else "full"
        outline = kit.outline(a.id, slots)
        out = KitEmitter(self)
        kit.emit(a.id, slots, region, out)
        group = _var(a.id)
        self.emit(f"_kit_fit(VGroup({', '.join(out.roots)}), {region!r})")
        self.emit(f"{group} = VGroup()")
        self._tag(group, a.id, "group")
        self.kit_reveals[a.id] = (outline, set())
        self.group_members[a.id] = [child.id for child in outline.children]
        for obj_id in [a.id, *self.group_members[a.id]]:
            self.boxes[obj_id] = ({"left": -3.3, "right": 3.3}.get(region, 0), -0.15)
            self.regions[obj_id] = region
            self.known.add(obj_id)
        self.visual_count += max(3, len(outline.items))
        self._reveal_kit(a.id, a.items)

    def _reveal_kit(self, kit_id, items):
        if kit_id not in self.kit_reveals or kit_id not in self.known:
            return
        outline, shown = self.kit_reveals[kit_id]
        kinds = {child.id: child.kind for child in outline.children}
        for item in outline.select_items(items):
            if item in shown:
                continue
            children = outline.item_children[item]
            if outline.equation_cameras:
                self._reveal_equation(kit_id, outline, item, shown)
                shown.add(item)
                continue
            if item in outline.motions:
                for line, seconds in outline.motions[item].lines:
                    self.emit(line, seconds)
                self.emit(f"self.add({_var(kit_id)}.add({', '.join(map(_var, children))}))")
                shown.add(item)
                continue
            anims = []
            roots = []
            for child in children:
                kind = kinds[child]
                if child.endswith((".label", ".icon")) and child.rsplit(".", 1)[0] in children:
                    if kinds[child.rsplit(".", 1)[0]] == "kit_tile":
                        continue  # The tile animates its own label and icon.
                var = _var(child)
                anims.append(f"{'Create' if kind in {'connector', 'curve'} else 'FadeIn'}({var})")
                roots.append(var)
            group = _var(kit_id)
            cue = outline.cues.get(item)
            duration = cue.reveal_seconds if cue else 0.8
            self.emit(f"self.play({', '.join(anims)}, run_time={duration:g})", duration)
            self.emit(f"self.add({group}.add({', '.join(roots)}))")
            shown.add(item)

    def _reveal_equation(self, kit_id, outline, item, shown):
        self.uses_motion_camera = True
        equation, caption = map(_var, outline.item_children[item])
        group = _var(kit_id)
        shot = outline.equation_cameras[item]
        frame = "self.camera.frame"
        if shot == "wide":
            camera = f"{frame}.animate.set_width(config.frame_width).move_to(ORIGIN)"
        else:
            requested_width = 8.2 if shot == "close_up" else 11.1
            focus = f"VGroup({equation}, {caption})"
            camera = (
                f"{frame}.animate.set_width(max({requested_width}, {focus}.width + 0.8, "
                f"({focus}.height + 0.8) * config.frame_width / config.frame_height))"
                f".move_to({focus}.get_center())"
            )
        anims = [f"FadeIn({caption})", camera]
        previous = next((name for name in reversed(outline.items) if name in shown), None)
        if previous:
            old_equation, old_caption = map(_var, outline.item_children[previous])
            self.emit(f"self.remove({group})")
            self.emit(f"{group}.remove({old_equation}, {old_caption})")
            self.emit(f"self.add({old_equation}, {old_caption})")
            anims += [f"TransformMatchingTex({old_equation}, {equation})", f"FadeOut({old_caption})"]
        else:
            anims.append(f"Write({equation})")
        duration = outline.cues[item].reveal_seconds
        self.emit(f"self.play({', '.join(anims)}, run_time={duration:g})", duration)
        self.emit(f"self.remove({equation}, {caption})")
        self.emit(f"self.add({group}.add({equation}, {caption}))")

    def op_focus(self, a: SpecActionV2):
        """Camera focus on a revealed kit item (``kit.item``) or a known object;
        ``all`` returns to the full frame. Framing comes from measured bounds."""
        seconds = min(max(a.seconds or 1.2, 0.4), 3.0)
        frame = "self.camera.frame"
        if (a.target or "all") == "all":
            if not self.uses_motion_camera:
                return
            self.emit(f"self.play({frame}.animate.set_width(config.frame_width).move_to(ORIGIN), "
                      f"run_time={seconds:g})", seconds)
            return
        members = []
        kit_id, _, item = a.target.rpartition(".")
        if kit_id in self.kit_reveals and item in self.kit_reveals[kit_id][1]:
            members = [_var(child) for child in self.kit_reveals[kit_id][0].item_children[item]]
        elif a.target in self.known:
            members = [_var(a.target)]
        if not members:
            return
        self.uses_motion_camera = True
        focus = f"VGroup({', '.join(members)})"
        width = (f"min(config.frame_width, max(4.5, {focus}.width * 2.2, "
                 f"{focus}.height * 2.2 * config.frame_width / config.frame_height))")
        self.emit(f"self.play({frame}.animate.set_width({width}).move_to({focus}.get_center()), "
                  f"run_time={seconds:g})", seconds)

    def op_reveal(self, a: SpecActionV2):
        self._reveal_kit(a.target, a.items)

    def op_add_text(self, a: SpecActionV2):
        if not a.id or a.text is None:
            return
        text = _literal(_wrapped_text(_clean(a.text), a.region))
        size = int(30 * (a.scale or 1.0))
        self._add_text_like(a, f"Text({text}, font_size={size}, color={_color(a.color)})", "text")

    def op_add_equation(self, a: SpecActionV2):
        if not a.id or a.tex is None:
            return
        tex = _literal(_clean(a.tex))
        size = int(44 * (a.scale or 1.0))
        self._add_text_like(
            a, f"MathTex({tex}, font_size={size}, color={_color(a.color)})", "equation"
        )

    def op_add_shape(self, a: SpecActionV2):
        if not a.id:
            return
        self._replace_existing(a.id)
        var = _var(a.id)
        shape = (a.shape or "circle").lower()
        color = _color(a.color, "BLUE")
        scale = a.scale or 1.0
        if shape in V2_POINT_SHAPES:
            # Points are relative to the anchor (at, else region slot) and are
            # emitted as absolute frame coordinates: no further move needed.
            x, y = self._xy(a)
            pts = [
                _pt(x + p[0] * scale, y + p[1] * scale)
                for p in (a.points or []) if len(p) >= 2
            ]
            if len(pts) < V2_POINT_SHAPES[shape]:
                return
            if shape == "line":
                self.emit(f"{var} = Line({pts[0]}, {pts[-1]}, color={color})")
            elif shape == "polyline":
                self.emit(
                    f"{var} = VMobject(stroke_color={color})"
                    f".set_points_as_corners([{', '.join(pts)}])"
                )
            else:
                self.emit(f"{var} = Polygon({', '.join(pts)}, color={color})")
            self._tag(var, a.id, "shape")
            if shape != "line":
                self._fill(var, a, color)
        else:
            if shape == "rect":
                w = a.width if a.width and a.width > 0 else 1.6 * scale
                h = a.height if a.height and a.height > 0 else 1.0 * scale
                self.emit(f"{var} = Rectangle(width={w:.2f}, height={h:.2f}, color={color})")
            else:
                constructor, is_3d = _shape_constructor(shape, color, scale)
                if is_3d:
                    self.use_3d = True
                self.emit(f"{var} = {constructor}")
            self._tag(var, a.id, "shape")
            angle = _arrow_rotation(shape, a.direction)
            if angle:
                self.emit(f"{var}.rotate({angle})")
            if shape != "rect":
                self._size(var, a)
            self._fill(var, a, color)
            x, y = self._place(var, a)
        self._register(a, x, y)
        self.visual_count += 1
        self._anim_line(a, var)

    def op_add_asset(self, a: SpecActionV2):
        if not a.id:
            return
        self._replace_existing(a.id)
        var = _var(a.id)
        asset_name = (a.asset or "").lower().replace(" ", "_")
        asset_path = ASSETS_DIR / f"{asset_name}.svg"
        if not asset_path.exists():
            self.emit(f'{var} = Circle(radius=0.5, color={_color(a.color, "BLUE")})')
        else:
            self.emit(f'{var} = SVGMobject("{asset_path}").set_color({_color(a.color, "WHITE")})')
        self._tag(var, a.id, "asset")
        scale = a.scale or 1.0
        if scale != 1.0:
            self.emit(f"{var}.scale({scale:.2f})")
        self._size(var, a)
        x, y = self._place(var, a)
        self._register(a, x, y)
        self.visual_count += 1
        self._anim_line(a, var)

    def op_add_axes(self, a: SpecActionV2):
        if not a.id:
            return
        self._replace_existing(a.id)
        var = _var(a.id)
        xr = a.x_range or [-3, 3, 1]
        yr = a.y_range or [-2, 2, 1]
        color = _color(a.color, "WHITE")
        x_len, y_len = self._region_limits(a.region)
        if a.width and a.width > 0:
            x_len = a.width
        if a.height and a.height > 0:
            y_len = a.height
        self.emit(
            f"{var} = Axes(x_range={xr!r}, y_range={yr!r}, "
            f"x_length={x_len:.2f}, y_length={y_len:.2f}, "
            f'axis_config={{"include_tip": True, "stroke_width": 2}})'
        )
        self._tag(var, a.id, "axes")
        x, y = self._place(var, a)
        self._register(a, x, y)
        self.axes_ids.add(a.id)
        if a.expr:
            expr = _safe_expr(a.expr)
            self.emit(f"{var}_plot = {var}.plot(lambda x: {expr}, color={color})")
            self._anim_line(a, f"{var}, {var}_plot", default_rt=1.8)
            self.emit(f"{var}_plot.set_color({color})")
            self.emit(f"{var} = VGroup({var}, {var}_plot)")
        else:
            self._anim_line(a, var, default_rt=1.5)
        self.visual_count += 1

    def op_add_bars(self, a: SpecActionV2):
        if not a.id or not a.values:
            return
        self._replace_existing(a.id)
        var = _var(a.id)
        vals = ", ".join(f"{v:.2f}" for v in a.values)
        color = _color(a.color, "BLUE")
        x_len, y_len = self._region_limits(a.region)
        if a.width and a.width > 0:
            x_len = a.width
        if a.height and a.height > 0:
            y_len = a.height
        names = [f"{i + 1}" for i in range(len(a.values))]
        self.emit(
            f"{var} = BarChart(values=[{vals}], bar_names={names}, "
            f"bar_colors=[{color}] * {len(a.values)}, bar_width=0.5, "
            f"x_length={x_len:.2f}, y_length={y_len:.2f})"
        )
        self._tag(var, a.id, "bars")
        x, y = self._place(var, a)
        self._register(a, x, y)
        self.visual_count += 1
        self._anim_line(a, var, default_rt=1.8)

    def op_add_group(self, a: SpecActionV2):
        children = [c for c in (a.children or []) if c != a.id and c in self.known]
        if not a.id or not children:
            return
        self._replace_existing(a.id)
        var = _var(a.id)
        self.emit(f"{var} = VGroup({', '.join(_var(c) for c in children)})")
        self._tag(var, a.id, "group")
        xs = [self.boxes.get(c, (0.0, -0.4))[0] for c in children]
        ys = [self.boxes.get(c, (0.0, -0.4))[1] for c in children]
        if a.container:
            box_id = f"{a.id}__box"
            box = _var(box_id)
            color = _color(a.color, "GREY_B")
            self.emit(
                f"{box} = SurroundingRectangle({var}, buff=0.2, corner_radius=0.15, color={color})"
            )
            self._tag(box, box_id, "container")
            self._fill(box, a, color)
            # The box is part of the group so moves/animations carry it along.
            self.emit(f"{var}.add({box})")
            self.visual_count += 1
            self._anim_line(a.model_copy(update={"anim": a.anim or "create"}), box, default_rt=1.0)
        self.group_members[a.id] = children
        self._register(
            a, sum(xs) / len(xs), sum(ys) / len(ys), region=self.regions.get(children[0])
        )

    def op_label(self, a: SpecActionV2):
        if not a.id or a.text is None or not a.target or a.target not in self.known:
            return
        self._replace_existing(a.id)
        var, target = _var(a.id), _var(a.target)
        text = _literal(_clean(a.text))
        self.emit(f"{var} = Text({text}, font_size=26, color={_color(a.color)})")
        self._tag(var, a.id, "label")
        relation = (a.relation or "").lower()
        if a.at and len(a.at) >= 2:
            self.emit(f"_fit({var}, 3.80, 0.65)")
            x, y = self._place(var, a)
        elif relation == "inside":
            self.emit(
                f"_fit({var}, min(3.8, max({target}.width - 0.3, 0.4)), "
                f"min(0.65, max({target}.height - 0.2, 0.25)))"
            )
            self.emit(f"{var}.move_to({target})")
            x, y = self.boxes.get(a.target, (0.0, -0.4))
        else:
            if relation in _RELATION_DIRS:
                direction = _RELATION_DIRS[relation]
            elif a.direction:
                direction = DIRECTIONS.get(a.direction.lower(), "DOWN")
            elif self.regions.get(a.target, "center") in {"bottom", "bottom_left", "bottom_right"}:
                direction = "UP"
            else:
                direction = "DOWN"
            self.emit(f"_fit({var}, 3.80, 0.65)")
            self.emit(f"{var}.next_to({target}, {direction}, buff=0.2)")
            x, y = self.boxes.get(a.target, (0.0, -0.4))
        self._register(a, x, y, region=self.regions.get(a.target, "center"))
        self._anim_line(a, var)

    def op_connect(self, a: SpecActionV2):
        if not a.id or not a.from_id or not a.to:
            return
        if a.from_id not in self.known or a.to not in self.known:
            return
        var, src, dst = _var(a.id), _var(a.from_id), _var(a.to)
        color = _color(a.color, "GREY_B")
        cls = _CONNECTOR_CLASSES.get((a.style or "arrow").lower(), "Arrow")

        def port(m: str, other: str, anchor: str | None) -> str:
            getter = _ANCHOR_GETTERS.get((anchor or "").lower())
            return f"{m}.{getter}" if getter else f"_face({m}, {other})"

        start = port(src, dst, a.from_anchor)
        end = port(dst, src, a.to_anchor)
        # always_redraw rebuilds the connector every frame, so it follows its
        # endpoints through moves; `become` keeps the tag attributes.
        self.emit(
            f"{var} = always_redraw(lambda: {cls}({start}, {end}, buff=0.05, "
            f"stroke_width=3, color={color}))"
        )
        self._tag(var, a.id, "connector")
        ax, ay = self.boxes.get(a.from_id, (0.0, -0.4))
        bx, by = self.boxes.get(a.to, (0.0, -0.4))
        self.boxes[a.id] = ((ax + bx) / 2, (ay + by) / 2)
        self.regions[a.id] = "center"
        self.known.add(a.id)
        self.visual_count += 1
        self._anim_line(a, var, default_rt=0.8)

    def op_move(self, a: SpecActionV2):
        if not a.id or a.id not in self.known:
            return
        x, y = self._xy(a)
        rt = min(max(a.seconds or 2.0, 0.2), 8.0)
        self.emit(f"self.play({_var(a.id)}.animate.move_to({_pt(x, y)}), run_time={rt:.2f})", rt)
        self.boxes[a.id] = (x, y)

    def op_transform(self, a: SpecActionV2):
        if not a.id or a.id not in self.known:
            return
        region = self.regions.get(a.id, "center")
        max_width, max_height = self._region_limits(region)
        new = f"{_var(a.id)}_t"
        if a.tex:
            self.emit(f"{new} = MathTex({_literal(_clean(a.tex))}, font_size=44)")
        elif a.text is not None:
            text = _literal(_wrapped_text(_clean(a.text), region))
            self.emit(f"{new} = Text({text}, font_size=30)")
        else:
            return
        self.emit(f"_fit({new}, {max_width:.2f}, {max_height:.2f})")
        self.emit(f"{new}.move_to({_var(a.id)})")
        self.emit(f"self.play(Transform({_var(a.id)}, {new}), run_time=2.0)", 2.0)
