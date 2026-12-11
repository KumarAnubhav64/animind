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
    spec = KitDraft(kit="binary_search", slots={"values": values, "target": target, "pacing": "compact"}).to_spec(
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


def test_guided_beats_separate_midpoint_comparison_and_decision():
    spec = KitDraft(kit="binary_search", slots={"values": VALUES, "target": 23}).to_spec(
        "Binary search", 37,
    )
    assert spec.validate_ids() == []
    expected = [f"step{i}{suffix}" for i in range(1, 4)
                for suffix in ("", "_midpoint", "_comparison", "_decision")]
    assert [beat.actions[0].items[0] for beat in spec.beats] == expected
    assert all(beat.actions[-1].op == "wait" for beat in spec.beats)
    code = compile_spec(spec, 37, mode="v2")
    assert "run_time=0.55" in code
    assert "m_diagram_step3_match" in code


def test_short_narration_preserves_a_complete_trace_with_compact_reveals():
    spec = KitDraft(kit="binary_search", slots={"values": VALUES, "target": 23}).to_spec(
        "Binary search", 8,
    )
    assert [b.actions[0].items[0] for b in spec.beats] == ["step1", "step2", "step3"]


@pytest.mark.render
def test_guided_cues_are_measurable_in_individual_beats(tmp_path):
    spec = KitDraft(kit="binary_search", slots={"values": VALUES, "target": 23}).to_spec(
        "Binary search", 39,
    )
    probe = asyncio.run(probe_scene(compile_spec(spec, 39, mode="v2"), tmp_path))
    relations = relations_from_spec(spec)
    defects = check_layout(probe, relations, check_unlabelled=True)
    assert not [defect for defect in defects if defect.severity == "blocking"], defects
    ids = {snapshot.beat: {obj.id for obj in snapshot.objects if obj.visible}
           for snapshot in probe.snapshots}
    assert "diagram.step1.midpoint" not in ids[0]
    assert "diagram.step1.midpoint" in ids[1]
    assert "diagram.step1.comparison" not in ids[1]
    assert "diagram.step1.comparison" in ids[2]
    assert "diagram.step1.decision" in ids[3]
    assert "diagram.step3.match" in ids[11]
