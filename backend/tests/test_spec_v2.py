"""Spec v2 vocabulary, compile modes (v1 / v1_tags / v2) and the tag contract.

The v1 goldens in tests/fixtures/specs/golden/ were generated with the
compiler as it was BEFORE the v2 work; the v1 path must keep producing them
byte for byte."""

import asyncio
import re
from pathlib import Path

import pytest

from app.pipeline.renderer import validate_visual_code
from app.pipeline.spec_compiler import compile_spec
from app.schemas.spec import SceneSpec, SceneSpecV2

FIXTURES = Path(__file__).parent / "fixtures" / "specs"
FIXTURE_SPECS = sorted(FIXTURES.glob("*.json"))


def _load(path: Path) -> SceneSpec:
    return SceneSpec.model_validate_json(path.read_text(encoding="utf-8"))


def _v2(beats: list[dict], title: str = "Test scene", layout: dict | None = None) -> SceneSpecV2:
    data = {"title": title, "beats": beats}
    if layout is not None:
        data["layout"] = layout
    return SceneSpecV2.model_validate(data)


def _lines_for(code: str, var: str) -> list[str]:
    """Generated lines that mention `var` as a whole identifier."""
    pattern = re.compile(rf"\b{re.escape(var)}\b")
    return [line.strip() for line in code.splitlines() if pattern.search(line)]


# ------------------------------------------------------------------ v1 / v1_tags


def test_fixture_specs_present():
    assert len(FIXTURE_SPECS) >= 3
    ops = {a.op for p in FIXTURE_SPECS for b in _load(p).beats for a in b.actions}
    assert {"label", "connect"} <= ops
    assert any(_load(p).layout and _load(p).layout.regions for p in FIXTURE_SPECS)


@pytest.mark.parametrize("path", FIXTURE_SPECS, ids=lambda p: p.stem)
def test_v1_compile_is_byte_identical_for_fixture_specs(path):
    golden = (FIXTURES / "golden" / f"{path.stem}.py").read_text(encoding="utf-8")
    spec = _load(path)
    assert compile_spec(spec) == golden
    assert compile_spec(spec, mode="v1") == golden


@pytest.mark.parametrize("path", FIXTURE_SPECS, ids=lambda p: p.stem)
def test_v1_tags_adds_only_tag_lines(path):
    spec = _load(path)
    v1 = compile_spec(spec)
    tagged = compile_spec(spec, mode="v1_tags")
    assert tagged != v1
    stripped = [
        line for line in tagged.splitlines()
        if "_tag(" not in line and "self.spec_beat" not in line
    ]
    assert stripped == v1.splitlines()
    # Tag contract: helper, title tag, one beat marker per beat.
    assert "def _tag(m, spec_id, kind):" in tagged
    assert '_tag(title, "title", "title")' in tagged
    for bi in range(len(spec.beats)):
        assert f"self.spec_beat = {bi}" in tagged
    assert validate_visual_code(tagged) is None


def test_v1_tags_tags_every_object_kind():
    spec = _load(FIXTURES / "photosynthesis_flow.json")
    code = compile_spec(spec, mode="v1_tags")
    for expected in (
        '_tag(m_leaf, "leaf", "shape")',
        '_tag(m_leaf_lbl, "leaf_lbl", "label")',
        '_tag(m_inputs_txt, "inputs_txt", "text")',
        '_tag(m_in_arrow, "in_arrow", "connector")',
        '_tag(m_eq, "eq", "equation")',
        '_tag(m_ax, "ax", "axes")',
        '_tag(m_rate, "rate", "curve")',
        '_tag(m_yield_bars, "yield_bars", "bars")',
    ):
        assert expected in code


def test_tag_helper_sets_attributes():
    spec = _load(FIXTURES / "archimedes_principle.json")
    code = compile_spec(spec, mode="v1_tags")
    helper = next(line for line in code.splitlines() if line.startswith("def _tag("))
    namespace: dict = {}
    exec(helper, namespace)

    class Dummy:
        pass

    m = Dummy()
    assert namespace["_tag"](m, "block", "shape") is m
    assert (m.spec_id, m.spec_kind) == ("block", "shape")


def test_v1_spec_has_no_add_group():
    spec = SceneSpec.model_validate({
        "title": "t",
        "beats": [{"description": "b", "actions": [
            {"op": "add_shape", "id": "a"},
            {"op": "add_group", "id": "g", "children": ["a"]},
        ]}],
    })
    assert any("unknown op 'add_group'" in issue for issue in spec.validate_ids())


# ------------------------------------------------------------------ v2 schema

_VALID_V2_BEATS = [
    {"description": "tank", "actions": [
        {"op": "set_title", "text": "Water tank"},
        {"op": "add_shape", "id": "tank", "shape": "rect", "width": 4, "height": 1.5,
         "fill": "blue", "at": [1.5, -0.5]},
        {"op": "add_shape", "id": "pipe", "shape": "line", "points": [[0, 0], [2, 0]], "at": [-4, 0]},
        {"op": "add_shape", "id": "path", "shape": "polyline", "points": [[0, 0], [1, 1], [2, 0]]},
        {"op": "add_shape", "id": "roof", "shape": "polygon", "points": [[0, 0], [1, 1], [2, 0]],
         "fill": "red", "fill_opacity": 0.5},
        {"op": "add_group", "id": "plant", "children": ["tank", "pipe"], "container": True},
        {"op": "label", "id": "tank_lbl", "text": "tank", "target": "tank", "relation": "inside"},
        {"op": "connect", "id": "flow", "from": "pipe", "to": "tank",
         "from_anchor": "right", "to_anchor": "left", "style": "double"},
        {"op": "animate", "target": "flow", "anim": "indicate"},
    ]},
]


def test_v2_validate_ids_passing_spec():
    assert _v2(_VALID_V2_BEATS).validate_ids() == []


@pytest.mark.parametrize(
    "action, needle",
    [
        ({"op": "add_shape", "id": "x", "shape": "hexagonal_prism"}, "shape 'hexagonal_prism'"),
        ({"op": "add_shape", "id": "x", "shape": "rect", "width": 2}, "rect needs 'width' and 'height'"),
        ({"op": "add_shape", "id": "x", "shape": "rect", "height": 2}, "rect needs 'width' and 'height'"),
        ({"op": "add_shape", "id": "x", "shape": "line", "points": [[0, 0]]}, "at least 2 points"),
        ({"op": "add_shape", "id": "x", "shape": "polyline"}, "at least 2 points"),
        ({"op": "add_shape", "id": "x", "shape": "polygon", "points": [[0, 0], [1, 1]]}, "at least 3 points"),
        ({"op": "add_shape", "id": "x", "shape": "line", "points": [[0, 0, 0], [1, 1]]}, "[x, y]"),
        ({"op": "add_group", "id": "g", "children": ["a", "ghost"]}, "child 'ghost'"),
        ({"op": "add_group", "id": "g", "children": []}, "add_group needs 'children'"),
        ({"op": "add_group", "id": "g", "children": ["later"]}, "child 'later'"),
        ({"op": "connect", "id": "c", "from": "a", "to": "b", "from_anchor": "middle"}, "from_anchor"),
        ({"op": "connect", "id": "c", "from": "a", "to": "b", "to_anchor": "north"}, "to_anchor"),
        ({"op": "connect", "id": "c", "from": "a", "to": "b", "style": "dashed"}, "style"),
        ({"op": "label", "id": "l", "text": "hi", "target": "a", "relation": "beside"}, "relation"),
        ({"op": "add_shape", "id": "x", "fill": "blue", "fill_opacity": 1.5}, "fill_opacity"),
        ({"op": "add_shape", "id": "x", "fill_opacity": -0.1}, "fill_opacity"),
    ],
)
def test_v2_validate_ids_rules(action, needle):
    beats = [{"description": "b", "actions": [
        {"op": "add_shape", "id": "a"},
        {"op": "add_shape", "id": "b", "shape": "square"},
        action,
        {"op": "add_shape", "id": "later"},
    ]}]
    issues = _v2(beats).validate_ids()
    assert issues, f"expected an issue for {action}"
    assert any(needle in issue for issue in issues), issues


def test_v2_validate_ids_keeps_v1_rules():
    beats = [{"description": "b", "actions": [
        {"op": "add_shape"},
        {"op": "connect", "id": "c", "from": "nope", "to": "nada"},
        {"op": "spin", "target": "x"},
    ]}]
    issues = _v2(beats).validate_ids()
    assert any("missing an 'id'" in i for i in issues)
    assert any("'nope'" in i for i in issues)
    assert any("unknown op 'spin'" in i for i in issues)


def test_v2_labels_and_connectors_are_referenceable():
    beats = [{"description": "b", "actions": [
        {"op": "add_shape", "id": "a"},
        {"op": "add_shape", "id": "b"},
        {"op": "connect", "id": "c", "from": "a", "to": "b"},
        {"op": "label", "id": "l", "text": "x", "target": "a"},
        {"op": "add_group", "id": "g", "children": ["a", "b", "c", "l"]},
        {"op": "animate", "target": "c"},
    ]}]
    assert _v2(beats).validate_ids() == []


# ------------------------------------------------------------------ v2 compile


def test_v2_rect_fill_exact_placement():
    spec = _v2([{"description": "b", "actions": [
        {"op": "add_shape", "id": "tank", "shape": "rect", "width": 4, "height": 1.5,
         "fill": "blue", "color": "white", "at": [1.5, -0.5]},
        # Same spot on purpose: v1 would nudge it away; v2 must not.
        {"op": "add_shape", "id": "float", "shape": "rect", "width": 1, "height": 0.5,
         "at": [1.5, -0.5]},
        {"op": "add_shape", "id": "edge", "shape": "circle", "at": [6.9, 2.0]},
    ]}])
    code = compile_spec(spec, mode="v2")
    tank = _lines_for(code, "m_tank")
    assert any("Rectangle(width=4.00, height=1.50" in line for line in tank)
    assert any(".set_fill(BLUE, opacity=0.85)" in line for line in tank)
    assert "m_tank.move_to([1.50, -0.50, 0])" in tank
    assert "m_float.move_to([1.50, -0.50, 0])" in code
    # Never clamped (the gate reports out-of-frame instead).
    assert "m_edge.move_to([6.90, 2.00, 0])" in code
    for var in ("m_tank", "m_float", "m_edge"):
        lines = _lines_for(code, var)
        assert not any(line.startswith("_keep_in_frame(") for line in lines), lines
        assert not any(line.startswith("_fit(") for line in lines), lines
    assert "_find_free_position" not in code
    assert '_tag(m_tank, "tank", "shape")' in code
    assert validate_visual_code(code) is None


def test_v2_fill_opacity_explicit():
    spec = _v2([{"description": "b", "actions": [
        {"op": "add_shape", "id": "a", "shape": "square", "fill": "red", "fill_opacity": 0.3},
        {"op": "add_shape", "id": "b"},
        {"op": "add_shape", "id": "c"},
    ]}])
    code = compile_spec(spec, mode="v2")
    assert "m_a.set_fill(RED, opacity=0.30)" in code


def test_v2_points_are_relative_to_at():
    spec = _v2([{"description": "b", "actions": [
        {"op": "add_shape", "id": "ln", "shape": "line", "points": [[0, 0], [2, 1]], "at": [-1, 1]},
        {"op": "add_shape", "id": "pl", "shape": "polyline", "points": [[0, 0], [1, 0], [1, 1]],
         "at": [2, -1]},
        {"op": "add_shape", "id": "pg", "shape": "polygon", "points": [[0, 0], [1, 0], [0, 1]],
         "at": [0, 0], "fill": "green"},
    ]}])
    code = compile_spec(spec, mode="v2")
    assert "m_ln = Line([-1.00, 1.00, 0], [1.00, 2.00, 0]" in code
    assert "m_pl = VMobject(" in code
    assert ".set_points_as_corners([[2.00, -1.00, 0], [3.00, -1.00, 0], [3.00, 0.00, 0]])" in code
    assert "m_pg = Polygon([0.00, 0.00, 0], [1.00, 0.00, 0], [0.00, 1.00, 0]" in code
    assert "m_pg.set_fill(GREEN, opacity=0.85)" in code
    # Point shapes are already absolute: no extra move.
    assert "m_ln.move_to(" not in code
    assert validate_visual_code(code) is None


def test_v2_region_placement_resolves_once():
    spec = _v2(
        [{"description": "b", "actions": [
            {"op": "add_shape", "id": "a", "shape": "rect", "width": 2, "height": 1, "region": "left"},
            {"op": "add_shape", "id": "b", "shape": "rect", "width": 2, "height": 1, "region": "panel"},
            {"op": "add_text", "id": "t", "text": "hello", "at": [0, 1]},
        ]}],
        layout={"regions": [{"name": "panel", "area": "right", "at": [3.0, 0.5]}]},
    )
    code = compile_spec(spec, mode="v2")
    assert "m_a.move_to([-3.40, -0.40, 0])" in code
    assert "m_b.move_to([3.00, 0.50, 0])" in code
    # Text keeps the _fit guard but is not clamped or nudged.
    assert any(line.startswith("_fit(m_t,") for line in _lines_for(code, "m_t"))
    assert "m_t.move_to([0.00, 1.00, 0])" in code
    assert "_keep_in_frame(" not in code.split("class VideoScene")[1]


def test_v2_connector_follows_objects():
    spec = _v2([{"description": "b", "actions": [
        {"op": "add_shape", "id": "hull", "shape": "rect", "width": 3, "height": 1, "at": [0, -1]},
        {"op": "add_text", "id": "force", "text": "buoyancy", "at": [0, 1.5]},
        {"op": "connect", "id": "up", "from": "hull", "to": "force",
         "from_anchor": "top", "to_anchor": "bottom", "color": "green"},
        {"op": "connect", "id": "ln", "from": "hull", "to": "force", "style": "line"},
        {"op": "connect", "id": "dbl", "from": "hull", "to": "force", "style": "double",
         "from_anchor": "center"},
        {"op": "move", "id": "hull", "at": [2, -1]},
    ]}])
    code = compile_spec(spec, mode="v2")
    assert (
        "m_up = always_redraw(lambda: Arrow(m_hull.get_top(), m_force.get_bottom(), "
        "buff=0.05" in code
    )
    assert "color=GREEN" in _lines_for(code, "m_up")[0]
    # Missing anchors fall back to the facing sides, resolved at runtime.
    assert "m_ln = always_redraw(lambda: Line(_face(m_hull, m_force), _face(m_force, m_hull)" in code
    assert "m_dbl = always_redraw(lambda: DoubleArrow(m_hull.get_center(), _face(m_force, m_hull)" in code
    assert "def _face(" in code
    assert '_tag(m_up, "up", "connector")' in code
    assert "self.play(m_hull.animate.move_to([2.00, -1.00, 0])" in code
    assert validate_visual_code(code) is None


def test_v2_group_container_tagged():
    spec = _v2([{"description": "b", "actions": [
        {"op": "add_shape", "id": "a", "shape": "rect", "width": 1, "height": 1, "at": [-1, 0]},
        {"op": "add_shape", "id": "b", "shape": "rect", "width": 1, "height": 1, "at": [1, 0]},
        {"op": "add_group", "id": "pair", "children": ["a", "b"], "container": True},
        {"op": "add_group", "id": "plain", "children": ["a"]},
        {"op": "move", "id": "pair", "at": [0, 1]},
    ]}])
    code = compile_spec(spec, mode="v2")
    assert "m_pair = VGroup(m_a, m_b)" in code
    assert '_tag(m_pair, "pair", "group")' in code
    assert "m_pair__box = SurroundingRectangle(m_pair, buff=0.2, corner_radius=0.15" in code
    assert '_tag(m_pair__box, "pair__box", "container")' in code
    assert "m_pair.add(m_pair__box)" in code
    assert '_tag(m_plain, "plain", "group")' in code
    assert "m_plain__box" not in code
    assert "self.play(m_pair.animate.move_to([0.00, 1.00, 0])" in code
    assert validate_visual_code(code) is None


def test_v2_label_relations():
    spec = _v2([{"description": "b", "actions": [
        {"op": "add_shape", "id": "box", "shape": "rect", "width": 3, "height": 1, "at": [0, 0]},
        {"op": "add_shape", "id": "s1", "shape": "dot", "at": [-5, -2]},
        {"op": "add_shape", "id": "s2", "shape": "dot", "at": [5, -2]},
        {"op": "label", "id": "in", "text": "inside", "target": "box", "relation": "inside"},
        {"op": "label", "id": "up", "text": "above", "target": "box", "relation": "above"},
        {"op": "label", "id": "lf", "text": "left", "target": "box", "relation": "left"},
        {"op": "label", "id": "dn", "text": "plain", "target": "box"},
    ]}])
    code = compile_spec(spec, mode="v2")
    assert "m_in.move_to(m_box)" in code
    assert "m_up.next_to(m_box, UP, buff=0.2)" in code
    assert "m_lf.next_to(m_box, LEFT, buff=0.2)" in code
    assert "m_dn.next_to(m_box, DOWN" in code
    assert '_tag(m_in, "in", "label")' in code
    assert "_keep_in_frame(m_in)" not in code
    assert validate_visual_code(code) is None


def test_v2_tag_contract_beats_and_title():
    spec = _v2([
        {"description": "one", "actions": [
            {"op": "set_title", "text": "Hello"},
            {"op": "add_shape", "id": "a"},
            {"op": "add_shape", "id": "b"},
        ]},
        {"description": "two", "actions": [{"op": "add_text", "id": "c", "text": "x"}]},
    ])
    code = compile_spec(spec, mode="v2")
    assert "def _tag(m, spec_id, kind):" in code
    assert '_tag(title, "title", "title")' in code
    body = code.split("def construct(self):")[1]
    assert body.index("self.spec_beat = 0") < body.index("title = Text(")
    assert body.index("self.spec_beat = 1") > body.index("m_b = ")
    assert body.index("self.spec_beat = 1") < body.index("m_c = ")


def test_v2_mode_accepts_v1_spec_and_fixture_specs():
    for path in FIXTURE_SPECS:
        code = compile_spec(_load(path), mode="v2")
        assert "_keep_in_frame(m_" not in code
        assert validate_visual_code(code) is None, path.name


def test_compile_spec_rejects_unknown_mode():
    with pytest.raises(ValueError):
        compile_spec(_load(FIXTURE_SPECS[0]), mode="v3")


# ------------------------------------------------------------------ smoke render


@pytest.mark.render
def test_v2_primitives_smoke_render(tmp_path):
    from app.pipeline.renderer import render_manim

    spec = _v2([{"description": "all new primitives", "actions": [
        {"op": "set_title", "text": "Primitives"},
        {"op": "add_shape", "id": "tank", "shape": "rect", "width": 3, "height": 1.2,
         "fill": "blue", "at": [-3, -0.5], "anim": "fade_in"},
        {"op": "add_shape", "id": "pipe", "shape": "line", "points": [[0, 0], [1.5, 0]],
         "at": [-1.2, -0.5], "anim": "fade_in"},
        {"op": "add_shape", "id": "zig", "shape": "polyline",
         "points": [[0, 0], [0.5, 0.5], [1, 0]], "at": [1, 1], "anim": "fade_in"},
        {"op": "add_shape", "id": "roof", "shape": "polygon",
         "points": [[0, 0], [1, 1], [2, 0]], "fill": "red", "fill_opacity": 0.5,
         "at": [2, -1], "anim": "fade_in"},
        {"op": "add_group", "id": "plant", "children": ["tank", "pipe"], "container": True},
        {"op": "label", "id": "lbl", "text": "tank", "target": "tank", "relation": "inside",
         "anim": "fade_in"},
        {"op": "connect", "id": "flow", "from": "pipe", "to": "roof", "from_anchor": "right",
         "to_anchor": "left", "style": "double"},
        {"op": "move", "id": "roof", "at": [3, -1.5], "seconds": 0.5},
    ]}])
    code = compile_spec(spec, mode="v2")
    for kind in ("shape", "group", "container", "label", "connector", "title"):
        assert f'"{kind}")' in code
    ok, err, video = asyncio.run(render_manim(code, tmp_path / "work", tmp_path / "media"))
    assert ok, err
    assert video and Path(video).is_file()


def test_v2_all_targets_reach_group_members_once():
    spec = _v2([{"description": "b", "actions": [
        {"op": "add_shape", "id": "a", "at": [-2, 0]},
        {"op": "add_shape", "id": "b", "at": [2, 0]},
        {"op": "add_shape", "id": "c", "at": [0, -2]},
        {"op": "add_group", "id": "g", "children": ["a", "b"]},
        {"op": "pulse", "target": "all"},
        {"op": "remove", "target": "all"},
    ]}])
    code = compile_spec(spec, mode="v2")
    assert "self.play(m_g.animate.scale(1.15), run_time=0.5)" in code
    assert "self.play(m_a.animate.scale(1.15)" not in code
    assert "self.play(FadeOut(VGroup(m_c, m_g)), run_time=0.8)" in code
