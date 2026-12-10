import asyncio
import re

import pytest

from app.pipeline.geometry_probe import probe_scene
from app.pipeline.kits.draft import KitDraft
from app.pipeline.layout_checks import check_layout, relations_from_spec
from app.pipeline.spec_compiler import compile_spec


def test_vector_rejects_the_zero_vector_direction_example():
    with pytest.raises(ValueError, match="nonzero vector"):
        KitDraft(kit="vector", slots={"x": 0, "y": 0}).to_spec("Vector", None)


@pytest.mark.render
@pytest.mark.parametrize(("x", "y"), [(3, 4), (-3, 4), (0, -4), (12, 1)])
def test_vector_probe_verifies_arrow_endpoints_and_units(tmp_path, x, y):
    spec = KitDraft(kit="vector", slots={"x": x, "y": y}).to_spec("Vector", 20)
    assert spec.validate_ids() == []
    code = compile_spec(spec, 20, "v2")
    lines = code.splitlines()
    arrow = next(line for line in lines if line.startswith("        m_diagram_arrow = Arrow("))
    assertions = [
        "        assert all(abs(a - b) < 0.0001 for a, b in zip(",
        "            m_diagram_arrow.get_start(), m_diagram_axes.c2p(0, 0)))",
        "        assert all(abs(a - b) < 0.0001 for a, b in zip(",
        f"            m_diagram_arrow.get_end(), m_diagram_axes.c2p({x}, {y})))",
        "        assert abs((m_diagram_axes.c2p(1, 0) - m_diagram_axes.c2p(0, 0))[0]",
        "                   - (m_diagram_axes.c2p(0, 1) - m_diagram_axes.c2p(0, 0))[1]) < 0.0001",
    ]
    code = code.replace(arrow, "\n".join([arrow, *assertions]), 1)
    probe = asyncio.run(probe_scene(code, tmp_path))
    defects = check_layout(probe, relations_from_spec(spec), check_unlabelled=True)
    assert not [d for d in defects if d.severity == "blocking"], defects


@pytest.mark.render
@pytest.mark.parametrize(("pattern", "replacement", "detail"), [
    (
        r"Arrow\(m_diagram_axes.c2p\(0, 0\), m_diagram_axes.c2p\(3, 4\)",
        "Arrow(m_diagram_axes.c2p(3, 4), m_diagram_axes.c2p(0, 0)",
        "tail and tip",
    ),
    (r"Arrow\(([^\n]+?), buff=0,", r"Arrow(\1, buff=0.12,", "tail and tip"),
    (r"x_length=([\d.]+)", r"x_length=\1 * 0.9", "equal unit lengths"),
])
def test_vector_geometry_catches_faults_bounding_boxes_miss(tmp_path, pattern, replacement, detail):
    spec = KitDraft(kit="vector", slots={"x": 3, "y": 4}).to_spec("Vector", 20)
    code, changes = re.subn(pattern, replacement, compile_spec(spec, 20, "v2"), count=1)
    assert changes == 1
    probe = asyncio.run(probe_scene(code, tmp_path))
    relations = relations_from_spec(spec)
    baseline = relations.model_copy(update={"coordinate_vectors": {}})
    assert not [d for d in check_layout(probe, baseline) if d.severity == "blocking"]
    assert any(
        d.check == "vector_geometry" and d.severity == "blocking" and detail in d.detail
        for d in check_layout(probe, relations)
    )
