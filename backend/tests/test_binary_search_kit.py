import asyncio

import pytest

from app.pipeline.geometry_probe import probe_scene
from app.pipeline.kits.binary_search import search_steps
from app.pipeline.kits.draft import KitDraft
from app.pipeline.layout_checks import check_layout, relations_from_spec
from app.pipeline.spec_compiler import compile_spec

VALUES = [3, 7, 11, 15, 19, 23, 27, 31, 35]


def test_midpoints_halve_the_active_range():
    steps = search_steps(VALUES, 23)
    assert [step.count for step in steps] == [9, 4, 1]
    assert [VALUES[step.middle] for step in steps] == [19, 27, 23]
    assert [(step.low, step.high) for step in steps] == [(0, 8), (5, 8), (5, 5)]


def test_missing_value_exhausts_the_range_and_unsorted_values_are_rejected():
    step = search_steps(VALUES, 24)[-1]
    assert step.next_low > step.next_high
    with pytest.raises(ValueError, match="sorted in ascending order"):
        KitDraft(kit="binary_search", slots={"values": [3, 2], "target": 3}).to_spec("Search", 20)


@pytest.mark.render
@pytest.mark.parametrize(("values", "target"), [(VALUES, 23), (list(range(15)), 14)])
def test_render_has_labeled_stable_cells_and_no_blocking_defects(tmp_path, values, target):
    spec = KitDraft(kit="binary_search", slots={"values": values, "target": target}).to_spec(
        f"Binary Search for {target}", 24,
    )
    probe = asyncio.run(probe_scene(compile_spec(spec, 24, mode="v2"), tmp_path))
    defects = check_layout(probe, relations_from_spec(spec), check_unlabelled=True)
    assert not [defect for defect in defects if defect.severity == "blocking"], defects
    by_id = {obj.id: obj for obj in probe.snapshots[-1].objects}
    steps = search_steps(values, target)
    for i, step in enumerate(steps, 1):
        for j, _ in enumerate(values, 1):
            obj = by_id[f"diagram.step{i}.cell{j}"]
            initial = by_id[f"diagram.step1.cell{j}"]
            assert obj.x0 == pytest.approx(initial.x0, abs=0.01)
            expected = "#163D52" if step.low <= j - 1 <= step.high else "#23262A"
            if j - 1 == step.middle:
                expected = "#20503C" if values[j - 1] == target else "#563D1F"
            assert obj.fill.upper() == expected
