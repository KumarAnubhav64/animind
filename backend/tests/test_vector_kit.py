import asyncio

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
