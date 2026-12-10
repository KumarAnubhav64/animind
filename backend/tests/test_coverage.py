import asyncio

from app.agents import studio_graph
from app.agents.coverage import CoverageReport, RequirementCoverage, align_requirements, coverage_prompt, is_grounded, revision_issues
from app.schemas.equation import EquationShot, shot_camera
from app.prompts.producer import FeasibilityReport

SCENES = [
    {"title": "Start", "narration": "We start with $100 at ten percent per year."},
    {"title": "Year 1", "narration": "After one year the balance is $110, so $100 times (1 plus 0.10)."},
]


def req(text, scene, quote):
    return RequirementCoverage(requirement=text, scene=scene, quote=quote)


def test_quote_must_appear_in_the_named_scene():
    assert is_grounded(req("year one", 2, "the balance is $110"), SCENES)
    assert is_grounded(req("formula", 2, "100 times (1 plus 0.10)"), SCENES)
    assert not is_grounded(req("year one", 1, "the balance is $110"), SCENES)
    assert not is_grounded(req("year three", 2, "the balance is $133.10"), SCENES)
    assert not is_grounded(req("year three", None, ""), SCENES)
    assert not is_grounded(req("year three", 7, "the balance is $110"), SCENES)
    assert not is_grounded(req("too short", 2, "balance"), SCENES)


def test_revision_names_gaps_and_what_to_keep():
    items = [req("show year one", 2, "the balance is $110"), req("compare with simple interest", None, "")]
    issues = revision_issues(items, SCENES)
    assert "compare with simple interest" in issues[0]
    assert issues[-1] == "Keep the narration that already covers: show year one."
    assert revision_issues(items[:1], SCENES) == []


def test_frozen_requirements_do_not_drift():
    report = CoverageReport(requirements=[req("reworded year one", 2, "the balance is $110")])
    items = align_requirements(report, ["show year one", "compare with simple interest"])
    assert [i.requirement for i in items] == ["show year one", "compare with simple interest"]
    assert is_grounded(items[0], SCENES) and not is_grounded(items[1], SCENES)
    assert "1. show year one" in coverage_prompt("t", {"scenes": SCENES}, ["show year one"])


def test_review_rejects_before_producer_when_topic_is_not_covered(monkeypatch):
    calls = []

    async def fake_call(model, messages, schema, **kwargs):
        calls.append(schema)
        if schema is CoverageReport:
            return CoverageReport(requirements=[req("derive the year-three formula", None, "")])
        return FeasibilityReport(approved=True)

    monkeypatch.setattr(studio_graph, "structured_call", fake_call)
    monkeypatch.setattr(studio_graph, "planner_llm", lambda: None)
    state = {"topic": "compound interest to year three", "project_id": None,
             "storyboard": {"scenes": SCENES}, "outline": None}
    out = asyncio.run(studio_graph.review_node(state))
    assert out["approved"] is False and "year-three" in out["issues"][0]
    assert out["topic_requirements"] == ["derive the year-three formula"]
    assert out["topic_coverage"] == [0, 1]
    assert calls == [CoverageReport]


def test_review_runs_producer_when_coverage_is_grounded(monkeypatch):
    seen = []

    async def fake_call(model, messages, schema, **kwargs):
        seen.append(messages[-1][1])
        if schema is CoverageReport:
            return CoverageReport(requirements=[req("year one", 2, "the balance is $110")])
        return FeasibilityReport(approved=True)

    monkeypatch.setattr(studio_graph, "structured_call", fake_call)
    monkeypatch.setattr(studio_graph, "planner_llm", lambda: None)
    state = {"topic": "t", "project_id": None, "storyboard": {"scenes": SCENES}, "outline": None}
    assert asyncio.run(studio_graph.review_node(state))["approved"] is True
    assert "never ask to remove or defer them" in seen[-1] and "year one" in seen[-1]


def test_emphasized_shot_always_zooms_in():
    assert shot_camera(EquationShot(terms=["0.10", r"\times", "10", "=", "1"], caption="c",
                                    camera="wide", emphasis=5)) == "close_up"
    assert shot_camera(EquationShot(terms=["1"], caption="c", camera="pan")) == "pan"
    assert shot_camera(EquationShot(terms=["1"], caption="c", camera="wide", emphasis=4)) == "wide"
