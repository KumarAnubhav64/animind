import asyncio

import pytest

from app.pipeline.geometry_probe import probe_scene
from app.pipeline.kits.registry import kit_outline
from app.pipeline.layout_checks import Relations, check_layout
from app.pipeline.spec_compiler import compile_spec
from app.schemas.spec import SceneSpecV2


def spec_for(kit, slots, *, items=None, reveal=None):
    spec = {"title": "Test", "beats": [{"description": "Diagram", "actions": [
        {"op": "use_kit", "id": "k1", "kit": kit, "slots": slots, "items": items},
    ]}]}
    if reveal:
        spec["beats"].append({"description": "Continuation", "actions": [
            {"op": "reveal", "target": "k1", "items": reveal},
        ]})
    return SceneSpecV2.model_validate(spec)


def test_pipeline_constructs_and_reveals_tagged_children():
    spec = spec_for("pipeline", {"steps": [{"label": "Inbox", "icon": "mail"},
                                            {"label": "Mail server", "icon": "server"},
                                            {"label": "Delivery"}]},
                    items=["step1"], reveal=["step3", "step2"])
    assert spec.validate_ids() == []
    code = compile_spec(spec, mode="v2")
    assert '_tag(m_k1_step1[0], "k1.step1", "kit_tile")' in code
    assert '_tag(m_k1_step1_label, "k1.step1.label", "label")' in code
    assert code.index("FadeIn(m_k1_step1)") < code.index("self.spec_beat = 1")
    assert code.index("self.spec_beat = 1") < code.index("FadeIn(m_k1_step2)")
    assert code.index("FadeIn(m_k1_step2)") < code.index("FadeIn(m_k1_step3)")


def test_unknown_icon_still_compiles_as_labelled_tile():
    spec = spec_for("pipeline", {"steps": [{"label": "First", "icon": "unknown"},
                                            {"label": "Second"}]})
    assert spec.validate_ids()
    assert "_kit_tile('First', None" in compile_spec(spec, mode="v2")


async def probe_kit(spec, tmp_path):
    outline = kit_outline(spec.beats[0].actions[0])
    relations = Relations(
        label_target=outline.label_target, connector_ends=outline.connector_ends,
        group_children={"k1": [part.id for part in outline.children]},
    )
    probe = await probe_scene(compile_spec(spec, mode="v2"), tmp_path)
    assert probe.tagged
    ids = {o.id for o in probe.snapshots[-1].objects if o.visible}
    assert {part.id for part in outline.children} <= ids
    defects = check_layout(probe, relations)
    assert not [defect for defect in defects if defect.severity == "blocking"], defects
    return defects


@pytest.mark.render
@pytest.mark.parametrize("direction", ["right", "down"])
def test_pipeline_max_slots_fits_safe_area(tmp_path, direction):
    spec = spec_for("pipeline", {"direction": direction, "steps": [
        {"label": "Very Long Pipeline Step" + str(i) * 4, "icon": "server"}
        for i in range(5)
    ]})
    assert spec.validate_ids() == []
    defects = asyncio.run(probe_kit(spec, tmp_path))
    assert not [defect for defect in defects if defect.check == "text_size"], defects
