import asyncio

import pytest

from app.pipeline.geometry_probe import probe_scene
from app.pipeline.layout_checks import relations_from_spec
from app.pipeline.spec_compiler import compile_spec
from app.prompts.spec_coder_kits import KITS_EXAMPLES
from test_kits_compile import probe_kit, spec_for


PRESSURE = next(example["slots"] for example in KITS_EXAMPLES if example["kit"] == "plot")
FLOATING = next(example["slots"] for example in KITS_EXAMPLES if example["kit"] == "force_diagram")


@pytest.mark.parametrize("expr", ["x +", "sqrt(x-6)", "x**x", "x.real", "1/x", "1e20*x"])
def test_reject_unsupported_or_out_of_range_curves(expr):
    slots = {**PRESSURE, "curves": [{"expr": expr, "label": "Pressure"}]}
    assert spec_for("plot", slots).validate_ids()


@pytest.mark.parametrize("slots", [
    {**PRESSURE, "x_range": [1, 0, 1]},
    {**PRESSURE, "y_range": [0, 40, 0]},
    {**PRESSURE, "y_range": [0, 40, 0.01]},
    {**PRESSURE, "marks": [{"x": 5, "label": "Outside"}]},
    {**FLOATING, "forces": []},
    {**FLOATING, "forces": FLOATING["forces"] * 2},
])
def test_invalid_structured_slots_are_reported(slots):
    assert spec_for("force_diagram" if "forces" in slots else "plot", slots).validate_ids()


@pytest.mark.render
@pytest.mark.parametrize(("kit", "slots"), [
    ("force_diagram", {"body": {"label": "Crate"}, "ground": True,
                       "forces": [{"label": "Pull", "direction": "right", "magnitude": 1}]}),
    ("force_diagram", FLOATING),
    ("force_diagram", {**FLOATING, "forces": [
        {"label": "Upward force", "direction": "up", "magnitude": 3},
        {"label": "Weight", "direction": "down", "magnitude": 3},
        {"label": "Resistance", "direction": "left", "magnitude": 2},
        {"label": "Forward thrust", "direction": "right", "magnitude": 2},
    ]}),
    ("plot", {"x_label": "Time", "y_label": "Distance", "curves": [{"expr": "x", "label": "Distance"}]}),
    ("plot", PRESSURE),
    ("plot", {**PRESSURE, "curves": [*PRESSURE["curves"], {"expr": "4*x", "label": "Second curve"}],
              "marks": [*PRESSURE["marks"], {"x": 4, "label": "At 4 m"}]}),
])
def test_rendered_force_and_plot_parts_pass_layout(tmp_path, kit, slots):
    spec = spec_for(kit, slots)
    assert spec.validate_ids() == []
    asyncio.run(probe_kit(spec, tmp_path))


@pytest.mark.render
def test_visual_pressure_increases_and_equal_forces_have_equal_lengths(tmp_path):
    spec = spec_for("plot", PRESSURE)
    pressure = asyncio.run(probe_scene(compile_spec(spec, mode="v2"), tmp_path / "pressure"))
    marks = {obj.id: obj for obj in pressure.snapshots[-1].objects}
    assert marks["k1.mark2"].y0 > marks["k1.mark1"].y0

    spec = spec_for("force_diagram", FLOATING)
    relations = relations_from_spec(spec)
    assert relations.connector_ends["k1.force1"] == ("k1.body", "k1.force1.label")
    force = asyncio.run(probe_scene(compile_spec(spec, mode="v2"), tmp_path / "force"))
    objects = {obj.id: obj for obj in force.snapshots[-1].objects}
    up, down = objects["k1.force1"], objects["k1.force2"]
    assert up.y1 > objects["k1.body"].y1 and down.y0 < objects["k1.body"].y0
    assert up.y1 - up.y0 == pytest.approx(down.y1 - down.y0, abs=0.03)


@pytest.mark.parametrize(("name", "expected"), [
    ("plot", ["Introduce both axes", "Draw Water pressure", "Read 9.8 kPa", "Read 29.4 kPa"]),
    ("force_diagram", ["Introduce Floating boat", "Show Buoyant force acting up", "Show Weight acting down"]),
    ("comparison", ["Explain AC", "Explain DC"]),
])
def test_boat_kits_generate_named_beats_and_reading_holds(name, expected):
    from app.pipeline.kits.draft import KitDraft

    draft = next(example for example in KITS_EXAMPLES if example["kit"] == name)
    spec = KitDraft.model_validate(draft).to_spec("Example", 30)
    assert [beat.description for beat in spec.beats] == expected
    assert all(beat.actions[-1].op == "wait" for beat in spec.beats)
