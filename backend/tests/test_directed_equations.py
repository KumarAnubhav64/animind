import asyncio

import pytest
from pydantic import ValidationError

from app.pipeline.geometry_probe import probe_scene
from app.pipeline.layout_checks import check_layout, relations_from_spec
from app.schemas.equation import EquationShot
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes.spec_coder import SpecCoderNode
from app.workflow.nodes.spec_coder_kits import SpecCoderKitsNode
from app.workflow.types import NodeContext


@pytest.mark.parametrize("command", [r"\input{file}", r"\include{file}", r"\unknown{x}", "{10"])
def test_director_equations_accept_only_supported_math(command):
    with pytest.raises(ValidationError):
        EquationShot(terms=[command], caption="Example")


@pytest.mark.render
@pytest.mark.parametrize("node", [SpecCoderKitsNode()])
def test_spec_coder_compiles_directors_camera_shots(node, tmp_path):
    shots = [
        {"terms": ["100", "+", "10", "=", "110"], "caption": "Year one", "camera": "wide"},
        {"terms": ["0.10", r"\times", "10", "=", "1"], "caption": "Extra interest",
         "camera": "close_up", "emphasis": 5},
        {"terms": ["100", "(1.1)^3", "=", "133.10"], "caption": "Year three", "camera": "pan"},
        {"terms": ["133.10", "-", "130", "=", "3.10"], "caption": "Difference", "camera": "wide"},
    ]
    duration = 18
    cues = [{"text": shot["caption"], "start": 3.2 + 4 * i, "end": 5.5 + 4 * i}
            for i, shot in enumerate(shots)]
    result = asyncio.run(node.run(
        {"title": "Compound interest", "equation_shots": shots,
         "narration_cues": cues, "audio_duration": duration},
        {}, NodeContext(graph_node_id=node.type, visit=1, workdir=tmp_path),
    ))
    assert result["spec_mode"] == "v2"
    assert "TransformMatchingTex(" in result["code"]
    spec = SceneSpecV2.model_validate_json(result["spec_json"])
    assert [beat.narration_cue for beat in spec.beats] == [1, 2, 3, 4]
    probe = asyncio.run(probe_scene(result["code"], tmp_path / "verification"))
    frames = {snap.beat: snap.camera_frame for snap in probe.snapshots}
    widths = [frames[i][2] - frames[i][0] for i in range(4)]
    centers = [(frames[i][2] + frames[i][0]) / 2 for i in range(4)]
    assert widths[1] < widths[2] < widths[0] == pytest.approx(widths[3])
    assert centers[1] < centers[0] < centers[2]
    assert centers[3] == pytest.approx(0)
    assert not [d for d in check_layout(probe, relations_from_spec(spec)) if d.severity == "blocking"]


def test_default_coder_draws_the_picture_with_the_equations_beside_it(monkeypatch):
    from app.workflow.nodes import spec_coder

    seen = {}

    async def generate_spec(state):
        seen.update(state)
        return {"spec_json": "{}", "code": "pass"}

    monkeypatch.setattr(spec_coder.scene_graph, "generate_spec", generate_spec)
    shots = [{"terms": ["100", r"\times", "1.1", "=", "110"], "caption": "Year one"},
             {"terms": ["110", r"\times", "1.1", "=", "121"], "caption": "Year two"}]
    state = {"title": "Growth", "visual_description": "A balance bar grows.", "equation_shots": shots}
    result = asyncio.run(SpecCoderNode().run(state, {}, NodeContext(graph_node_id="spec_coder", visit=1)))
    assert result["spec_path"] is True and seen["equation_shots"] is None
    assert seen["visual_description"].startswith("A balance bar grows.")
    assert "$110 \\times 1.1 = 121$" in seen["visual_description"]


@pytest.mark.parametrize(("term", "expected"), [
    ("$100", r"\$100"), ("100 × 1.1", r"100 \times 1.1"), ("$x+1$", "x+1"), (r"\quad", r"\quad"),
])
def test_director_equation_terms_accept_common_model_habits(term, expected):
    assert EquationShot(terms=[term], caption="c").terms == [expected]


def test_invalid_equation_shots_fall_back_without_failing_the_storyboard():
    from app.schemas import Storyboard

    board = Storyboard(title="t", description="d", scenes=[
        {"title": "a", "narration": "n", "visual_description": "v",
         "equation_shots": [{"terms": [r"\input{x}"], "caption": "c"}, {"terms": ["1"], "caption": "c"}]},
        {"title": "b", "narration": "n", "visual_description": "v",
         "equation_shots": [{"terms": ["$100"], "caption": "c"}, {"terms": ["1"], "caption": "c"}]},
    ])
    assert board.scenes[0].equation_shots is None
    assert board.scenes[1].equation_shots[0].terms == [r"\$100"]


def test_unfinished_equation_shots_are_sent_back():
    from app.schemas.equation import unfinished_shots

    board = {"scenes": [{"equation_shots": [
        {"terms": ["300", r"\\times", "9.8", "="]},
        {"terms": ["1000", r"\\times", "1.5", r"\\approx"]},
        {"terms": ["300", r"\\times", "9.8", "=", "2940"]},
        {"terms": ["x", "-", "1"]},
    ]}]}
    issues = unfinished_shots(board)
    assert len(issues) == 2 and "shot 1" in issues[0] and "shot 2" in issues[1]


def test_spoken_calculations_must_be_shown():
    from app.schemas.equation import unshown_calculations

    spoken = "Ten percent of $121 is $12.10, so $121 plus $12.10 equals $133.10."
    board = {"scenes": [
        {"narration": spoken, "visual_description": "Bars grow."},
        {"narration": spoken, "visual_description": "Bars grow.",
         "equation_shots": [{"terms": ["121", "+", "12.10", "=", "133.10"]}]},
        {"narration": spoken, "visual_description": "Phase 2: equation 121 + 12.10 = 133.10 below."},
        {"narration": "A boat floats because water pushes up harder underneath.", "visual_description": "Hull."},
    ]}
    issues = unshown_calculations(board)
    # A brief that mentions the equation is not enough: only shots reach the screen.
    assert [issue.split(" ")[1] for issue in issues] == ["1", "3"]


def test_spoken_arithmetic_in_words_must_be_shown():
    from app.schemas.equation import unshown_calculations

    board = {"scenes": [
        # Real Director output: math spoken in words, with the numbers only in the
        # visual brief. Kits and Default render equations from shots, not briefs.
        {"narration": "After year one, the balance becomes $110 because 10% of $100 is $10, "
                      "which joins the original amount.",
         "visual_description": "Phase 1: a $100 bar grows to $110."},
        {"narration": "Year two multiplies the new $110 by the same factor 1.10 to reach $121.",
         "visual_description": "Tiles show $110 × 1.10 = $121 under each year."},
        {"narration": "In 1905, Einstein published 4 papers that changed physics.",
         "visual_description": "A timeline."},
    ]}
    issues = unshown_calculations(board)
    assert [issue.split(" ")[1] for issue in issues] == ["1", "2"]


def test_numbers_without_arithmetic_are_not_a_calculation():
    from app.schemas.equation import _spoken_calculation

    assert _spoken_calculation("With 2, 9, 4, and 7 on the table, checking 9 tells us nothing "
                               "about which side holds 7: the cards are out of order.") is None
