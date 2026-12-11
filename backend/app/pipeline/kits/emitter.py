"""Emit Manim construction code for kits."""
from app.pipeline.icons import icon_path
from app.pipeline.spec_compiler import _var

KIT_HELPERS_SOURCE = '''
def _kit_text(label, width, font_size=26):
    text = Text(label, font_size=font_size)
    if text.width <= width:
        return text
    # Measure the wrapped lines in the actual Manim font. A long token may
    # need a line break even when the label contains no whitespace.
    lines = []
    line = ""
    for word in label.split():
        candidate = f"{line} {word}".strip()
        if Text(candidate, font_size=font_size).width <= width:
            line = candidate
            continue
        if line:
            lines.append(line)
        line = ""
        for char in word:
            if line and Text(line + char, font_size=font_size).width > width:
                lines.append(line)
                line = ""
            line += char
    if line:
        lines.append(line)
    return Text("\\n".join(lines), font_size=font_size)


def _kit_tile(label, icon, color, width=2.2, height=1.5, compact=False):
    inset = 0.28
    text = _kit_text(label, width - inset - (0.55 if compact and icon else 0))
    image = None
    content = VGroup(text)
    if icon:
        image = SVGMobject(icon).set_fill(opacity=0).set_stroke(WHITE, 3)
        image.scale_to_fit_height(0.38 if compact else 0.55)
        content = VGroup(image, text).arrange(RIGHT if compact else DOWN, buff=0.13)
    panel = RoundedRectangle(
        width=width, height=max(height, content.height + 0.23),
        corner_radius=0.15, color=color, fill_color=color, fill_opacity=0.85,
    )
    content.move_to(panel)
    return VGroup(panel, content), text, image


def _kit_fit(group, region):
    width = 6.0 if region in ("left", "right") else 12.8
    x = {"left": -3.3, "right": 3.3}.get(region, 0)
    group.scale(min(1, width / max(group.width, 0.001), 4.2 / max(group.height, 0.001)))
    group.move_to([x, -0.15, 0])


'''


class KitEmitter:
    def __init__(self, compiler):
        self.compiler = compiler
        self.roots: list[str] = []

    def line(self, code: str) -> None:
        self.compiler.emit(code)

    def tag(self, var: str, child_id: str, kind: str) -> None:
        self.compiler._tag(var, child_id, kind)

    @staticmethod
    def var(child_id: str) -> str:
        return _var(child_id)

    def tile(self, child_id, label, icon, color, *, width=2.2, height=1.5, compact=False):
        var = self.var(child_id)
        label_var = self.var(f"{child_id}.label")
        icon_var = self.var(f"{child_id}.icon")
        path = icon_path(icon) if icon else None
        self.line(
            f"{var}, {label_var}, {icon_var} = _kit_tile("
            f"{label!r}, {str(path) if path else None!r}, {color!r}, "
            f"{width}, {height}, {compact})"
        )
        self.tag(f"{var}[0]", child_id, "kit_tile")
        self.tag(label_var, f"{child_id}.label", "label")
        if path:
            self.tag(icon_var, f"{child_id}.icon", "asset")
        self.roots.append(var)
        return var

    def text(self, child_id, label, width, *, size=22, kind="text"):
        var = self.var(child_id)
        self.line(f"{var} = _kit_text({label!r}, {width}, {size})")
        self.tag(var, child_id, kind)
        self.roots.append(var)
        return var

    def object(self, child_id, kind, expression):
        var = self.var(child_id)
        self.line(f"{var} = {expression}")
        self.tag(var, child_id, kind)
        self.roots.append(var)
        return var
