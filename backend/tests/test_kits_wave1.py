import asyncio

import pytest

from app.pipeline.kits.registry import visible_kits
from test_kits_compile import probe_kit, spec_for


@pytest.mark.render
@pytest.mark.parametrize(("kit", "slots"), [
    ("labelled_diagram", {"center": {"label": "Boat", "icon": "boat"},
                          "parts": [{"label": "Hull"}, {"label": "Keel"}]}),
    ("labelled_diagram", {"center": {"label": "Boat", "icon": "boat"},
                          "parts": [{"label": f"Part {i}", "side": "left" if i < 3 else "top"}
                                    for i in range(6)]}),
    ("comparison", {"left": {"title": "AC", "points": ["Reverses"]},
                    "right": {"title": "DC", "points": ["One direction"]}}),
    ("comparison", {"left": {"title": "AC", "icon": "plug", "points": ["Direction reverses with time"] * 3},
                    "right": {"title": "DC", "icon": "battery", "points": ["Current flows in one direction"] * 3},
                    "verdict": "Both deliver energy"}),
    ("key_points", {"heading": "Boat", "lines": ["Water pushes upward"]}),
    ("key_points", {"heading": "Boat", "icon": "boat",
                    "lines": ["Water pushes upward", "Gravity pulls downward", "The forces balance"]}),
])
def test_wave1_probe(tmp_path, kit, slots):
    spec = spec_for(kit, slots)
    assert spec.validate_ids() == []
    asyncio.run(probe_kit(spec, tmp_path))


def test_hidden_kit_and_callout_side_limit():
    assert "key_points" not in {kit.name for kit in visible_kits()}
    spec = spec_for("labelled_diagram", {"center": {"label": "Boat"},
                    "parts": [{"label": "Part", "side": "left"}] * 4})
    assert "at most 3 callouts" in "\n".join(spec.validate_ids())
