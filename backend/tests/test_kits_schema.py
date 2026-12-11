import pytest
from pydantic import Field

from app.pipeline.kits import registry
from app.pipeline.kits.base import ChildSpec, IconName, Kit, KitLabel, KitOutline, SlotsModel
from app.schemas.spec import SceneSpecV2


class Step(SlotsModel):
    label: KitLabel
    icon: IconName = None


class DummyKit(Kit):
    name = "dummy"
    use_when = "tests"

    class Slots(SlotsModel):
        steps: list[Step] = Field(min_length=2, max_length=5)

    def outline(self, kit_id, slots):
        items = [f"step{i + 1}" for i in range(len(slots.steps))]
        return KitOutline(
            children=[ChildSpec(f"{kit_id}.{item}", "kit_tile", f"steps[{i}]")
                      for i, item in enumerate(items)],
            items=items,
        )

    def emit(self, kit_id, slots, region, out):
        raise AssertionError("Schema tests do not emit code")


@pytest.fixture(autouse=True)
def dummy(monkeypatch):
    monkeypatch.setitem(registry._KITS, "dummy", DummyKit())


def kit(**changes):
    return {"op": "use_kit", "id": "k1", "kit": "dummy",
            "slots": {"steps": [{"label": "First"}, {"label": "Second"}]}, **changes}


def validate(*actions):
    return SceneSpecV2.model_validate({
        "title": "Test", "beats": [{"description": "Test", "actions": actions}],
    }).validate_ids()


def test_kit_registers_children_for_later_actions():
    assert validate(kit(), {"op": "connect", "id": "edge", "from": "k1.step1",
                            "to": "k1.step2"}) == []


@pytest.mark.parametrize(("changes", "message"), [
    ({"kit": "flowchart"}, "unknown kit"),
    ({"id": "k.1"}, "without a dot"),
    ({"slots": {"steps": [{"label": "First"}]}}, "at least 2"),
    ({"slots": {"steps": [{"label": "First"}] * 6}}, "at most 5"),
    ({"slots": {"steps": [{"label": "x" * 29}, {"label": "Second"}]}}, "at most 28"),
    ({"slots": {"steps": [{"label": "a b c d e"}, {"label": "Second"}]}}, "at most 4 words"),
    ({"slots": {"steps": [{"label": "First", "icon": "mailbx"}, {"label": "Second"}]}}, "mailbox"),
    ({"items": ["step9"]}, "unknown kit items"),
])
def test_slot_validation(changes, message):
    assert message in "\n".join(validate(kit(**changes)))


def test_reveal_requires_prior_kit_and_known_items():
    reveal = {"op": "reveal", "target": "k1", "items": ["step9"]}
    assert "defined earlier" in "\n".join(validate(reveal, kit()))
    assert "step9" in "\n".join(validate(kit(), reveal))
    assert validate(kit(items=[]), {**reveal, "items": "all"}) == []
