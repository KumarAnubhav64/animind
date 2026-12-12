import asyncio
import json
import math
from pathlib import Path

import pytest

from app.agents.question_solver import (
    SolvedQuestion, SolveError, _chunk_steps, build_storyboard, check_answers, evaluate,
    MAX_LINES_PER_SCENE, MAX_STEPS_PER_SCENE,
)
from app.pipeline.kits.draft import KitDraft
from app.pipeline.kits.incline import _as_tex, readable, rows, split_chain
from test_kits_compile import probe_kit, spec_for

SOLUTION = json.loads((Path(__file__).parent / "fixtures" / "rolling_cylinder_solution.json").read_text())


def solution(**changes):
    return SolvedQuestion.model_validate({**SOLUTION, **changes})


def test_evaluate_arithmetic_and_functions():
    assert evaluate("sqrt(4*g*h/3)", {"g": 10, "h": 1.2}) == pytest.approx(4)
    assert evaluate("2*g*sin(theta)/3", {"g": 10, "theta": math.pi / 6}) == pytest.approx(10 / 3)


@pytest.mark.parametrize("formula", ["__import__('os')", "g.real", "open('x')", "[1][0]", "x", "lambda: 1"])
def test_evaluate_rejects_anything_but_arithmetic(formula):
    with pytest.raises((SolveError, SyntaxError)):
        evaluate(formula, {"g": 10})


def test_check_answers_accepts_the_verified_solution():
    assert check_answers(solution()) == []


def test_check_answers_catches_a_wrong_value():
    answers = [{**SOLUTION["answers"][0], "value": 5 / 3}, *SOLUTION["answers"][1:]]
    problems = check_answers(solution(answers=answers))
    assert len(problems) == 1 and "3.33333" in problems[0]


def test_storyboard_walks_question_forces_working_answer():
    board = build_storyboard(solution())
    titles = [scene.title for scene in board.scenes]
    assert titles[:2] == ["The question", "Forces on the body"] and titles[-1] == "The answer"
    assert all(title.startswith("Solving") for title in titles[2:-1])
    working = [step for scene in board.scenes[2:-1] for step in scene.kit_draft["slots"]["steps"]]
    assert working == [step["tex"] for step in SOLUTION["steps"]]
    for scene in board.scenes:
        draft = KitDraft.model_validate(scene.kit_draft)
        assert draft.to_spec(scene.title, 20).validate_ids() == []
    assert board.scenes[-1].kit_draft["slots"]["answer"]


def test_working_chunks_fit_the_panel_and_stay_balanced():
    chunks = _chunk_steps(solution().steps)
    assert sum(len(chunk) for chunk in chunks) == len(SOLUTION["steps"])
    for chunk in chunks:
        assert len(chunk) <= MAX_STEPS_PER_SCENE
        assert sum(rows(step.tex) for step in chunk) <= MAX_LINES_PER_SCENE


def test_long_equality_chain_splits_and_short_one_stays():
    assert split_chain("a = \\tfrac23 g\\sin\\theta") == ["a = \\tfrac23 g\\sin\\theta"]
    assert split_chain("f = \\tfrac12 ma = \\tfrac12\\cdot 2\\cdot\\tfrac{10}{3} = \\tfrac{10}{3}") == [
        "f = \\tfrac12 ma", "= \\tfrac12\\cdot 2\\cdot\\tfrac{10}{3} = \\tfrac{10}{3}"]
    assert readable("\\sqrt{\\tfrac{4gh}{3}}") == "\\sqrt{\\frac{4gh}{3}}"


def test_plain_word_labels_become_text():
    assert _as_tex("solid cylinder") == "\\text{solid cylinder}"
    assert _as_tex("m") == "m" and _as_tex("m = 2\\,\\text{kg}") == "m = 2\\,\\text{kg}"


INCLINE = {"angle_deg": 30, "body": "cylinder", "body_label": "solid cylinder", "height_label": "h",
           "roll": True, "forces": [{"kind": "weight", "label": "mg"}, {"kind": "normal", "label": "N"},
                                    {"kind": "friction_up", "label": "f"}],
           "steps": [step["tex"] for step in SOLUTION["steps"][5:9]],
           "answer": "v = 4\\,\\text{m/s}"}


@pytest.mark.parametrize("slots", [
    {**INCLINE, "angle_deg": 75},
    {**INCLINE, "forces": INCLINE["forces"] + [{"kind": "weight", "label": "W"}]},
    {**INCLINE, "forces": INCLINE["forces"] + [{"kind": "friction_down", "label": "f"}]},
])
def test_incline_rejects_bad_slots(slots):
    assert spec_for("incline", slots).validate_ids()


@pytest.mark.render
@pytest.mark.parametrize("slots", [
    INCLINE,
    {**INCLINE, "angle_deg": 55, "body": "block", "roll": False, "body_label": "m",
     "forces": [{"kind": "weight", "label": "mg"}, {"kind": "normal", "label": "N"},
                {"kind": "friction_up", "label": "\\mu N"}], "answer": None},
])
def test_incline_renders_without_blocking_defects(tmp_path, slots):
    spec = spec_for("incline", slots)
    assert spec.validate_ids() == []
    asyncio.run(probe_kit(spec, tmp_path))
