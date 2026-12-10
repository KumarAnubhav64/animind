import asyncio

import pytest

from app.pipeline.checklist import build_checklist
from app.pipeline.layout_checks import relations_from_spec, top_level_ids
from app.prompts.spec_repair import spec_repair_user_prompt
from test_kits_compile import probe_kit, spec_for


def _pipeline(**options):
    return spec_for("pipeline", {"steps": [{"label": "First"}, {"label": "Second"}]}, **options)


def test_reveals_drive_coverage_and_repair_guards():
    spec = _pipeline(items=["step1"], reveal=["step1", "step2"])
    rel = relations_from_spec(spec)
    assert rel.beat_adds[0] == ["k1", "k1.step1", "k1.step1.label"]
    assert rel.beat_adds[1] == ["k1.step2", "k1.step2.label", "k1.e1"]
    assert rel.label_target["k1.step2.label"] == "k1.step2"
    assert top_level_ids(spec) == {"k1"}
    prompt = spec_repair_user_prompt(spec, "", "", "layout", [{"object_ids": ["k1.step2.label"]}])
    assert "kit k1, steps[1].label" in prompt


def test_checklist_prioritizes_kit_relevance():
    items = build_checklist(_pipeline(), "One sentence.", "One visual.")
    assert items[0].kind == "relevance"
    assert items[0].object_ids == ["k1.step1", "k1.step2"]
    assert len(items) == 2


@pytest.mark.render
def test_kit_reveal_coverage_matches_real_probe(tmp_path):
    asyncio.run(probe_kit(_pipeline(items=["step1"], reveal=["step2"]), tmp_path))
