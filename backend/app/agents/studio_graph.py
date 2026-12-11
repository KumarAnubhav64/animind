"""Studio graph: Writer -> Director -> Producer, with revision loop.

Writer structures the explanation, Director storyboards it, Producer reviews
feasibility; rejected storyboards go back to the Director (max 2 revisions).
"""

import json
import logging
from typing import Any, NotRequired, TypedDict

from app.agents.llm import planner_llm
from app.agents.structured import structured_call
from app.agents.coverage import (
    COVERAGE_SYSTEM_PROMPT,
    CoverageReport,
    align_requirements,
    coverage_prompt,
    is_grounded,
    revision_issues,
)
from app.agents.student import STUDENT_SYSTEM_PROMPT, StudentReport, grounded_doubts, student_issues, student_prompt
from app.config import get_settings
from app.prompts.director import (
    DIRECTOR_SYSTEM_PROMPT,
    EQUATION_DIRECTION,
    director_revision_prompt,
    director_user_prompt,
)
from app.prompts.producer import FeasibilityReport, PRODUCER_SYSTEM_PROMPT
from app.prompts.writer import ScriptOutline, WRITER_SYSTEM_PROMPT
from app.schemas import Storyboard
from app.schemas.equation import unfinished_shots, unshown_calculations
from app.pipeline.events import publish
from app.workflow.overrides import prompt_override

logger = logging.getLogger("animind.studio")

MAX_REVISIONS = 2


class StudioState(TypedDict):
    project_id: str | None
    topic: str
    audience_level: str
    subject: str | None
    research_brief: dict | None
    outline: dict | None
    storyboard: dict | None
    issues: list[str]
    revisions: int
    approved: bool
    scene_limit: NotRequired[int]
    equation_direction: NotRequired[bool]
    topic_requirements: NotRequired[list[str] | None]
    topic_coverage: NotRequired[list[int] | None]
    student_review: NotRequired[dict | None]


async def research_node(state: StudioState) -> dict[str, Any]:
    settings = get_settings()
    if not settings.research_enabled:
        return {"research_brief": None}
    from app.agents.researcher import research_topic

    brief = await research_topic(
        state["topic"],
        state["audience_level"],
        state.get("subject"),
        project_id=state.get("project_id"),
    )
    if brief and state.get("project_id"):
        from app.db.repositories import project_repo

        project_repo.update(
            state["project_id"],
            research_brief=json.dumps(brief, ensure_ascii=False),
        )
    return {"research_brief": brief or None}


async def write_node(state: StudioState) -> dict[str, Any]:
    subject = f"\nSubject: {state['subject']}" if state["subject"] else ""
    from app.agents.researcher import brief_to_text

    research = brief_to_text(state.get("research_brief"))
    research_block = (
        f"\n\nWeb research brief (ground your outline in these — prefer the "
        f"analogies and correct any misconception):\n{research}"
        if research
        else ""
    )
    outline = await structured_call(
        planner_llm(),
        [
            ("system", prompt_override("writer", WRITER_SYSTEM_PROMPT)),
            ("human", f"Topic: {state['topic']}\nAudience level: {state['audience_level']}{subject}{research_block}"),
        ],
        ScriptOutline,
        project_id=state.get("project_id"),
    )
    logger.info("writer outline: %s ideas", len(outline.key_ideas))
    if state.get("project_id"):
        await publish(state["project_id"], {"type": "workflow", "agent": "Writer", "node": "write", "message": f"Outlined {len(outline.key_ideas)} teaching ideas from intuition to formalism.", "details": {"ideas": len(outline.key_ideas)}})
    return {"outline": outline.model_dump()}


async def direct_node(state: StudioState) -> dict[str, Any]:
    from app.agents.researcher import brief_to_text

    research = brief_to_text(state.get("research_brief"))
    if state["issues"]:
        prompt = director_revision_prompt(
            json.dumps(state["storyboard"], indent=2), state["issues"]
        )
    else:
        prompt = director_user_prompt(
            json.dumps(state["outline"], indent=2),
            state["topic"],
            state["audience_level"],
            state["subject"],
            research_brief=research,
        )
    limit = state.get("scene_limit", get_settings().max_scenes)
    prompt += f"\n\nChoose the number of scenes the explanation needs, from 1 to {limit}."
    prompt += "\nCover everything the topic explicitly asks the video to show, derive or compare."
    if state.get("equation_direction"):
        prompt += EQUATION_DIRECTION
    storyboard = await structured_call(
        planner_llm(),
        [("system", prompt_override("director", DIRECTOR_SYSTEM_PROMPT)), ("human", prompt)],
        Storyboard,
        project_id=state.get("project_id"),
    )
    logger.info("director storyboard: %s scenes (revision %s)", len(storyboard.scenes), state["revisions"])
    if state.get("project_id"):
        await publish(state["project_id"], {"type": "workflow", "agent": "Director", "node": "direct", "message": f"Mapped the explanation into {len(storyboard.scenes)} scenes with explicit visual intent.", "details": {"scenes": len(storyboard.scenes), "revision": state["revisions"]}})
    return {"storyboard": storyboard.model_dump(), "issues": []}


async def review_node(state: StudioState) -> dict[str, Any]:
    limit = state.get("scene_limit", get_settings().max_scenes)
    count = len((state.get("storyboard") or {}).get("scenes", []))
    if count > limit:
        return {"approved": False, "issues": [
            f"Combine related scenes into at most {limit} scenes while preserving every key idea."
        ]}
    scenes = (state.get("storyboard") or {}).get("scenes", [])
    frozen = state.get("topic_requirements")
    report = await structured_call(
        planner_llm(),
        [("system", COVERAGE_SYSTEM_PROMPT),
         ("human", coverage_prompt(state["topic"], state["storyboard"], frozen))],
        CoverageReport,
        project_id=state.get("project_id"),
    )
    items = align_requirements(report, frozen)
    requirements = [item.requirement for item in items]
    board = state.get("storyboard") or {}
    gaps = revision_issues(items, scenes) + unfinished_shots(board)
    if state.get("equation_direction"):
        gaps += unshown_calculations(board)
    covered = sum(is_grounded(item, scenes) for item in items)
    logger.info("coverage: %s/%s topic requirements grounded", covered, len(items))
    if state.get("project_id"):
        await publish(state["project_id"], {"type": "workflow", "agent": "Producer", "node": "coverage", "message": f"Topic coverage: {covered}/{len(items)} requests grounded in narration.", "details": {"requirements": [{**item.model_dump(), "grounded": is_grounded(item, scenes)} for item in items]}})
    if gaps:
        return {"approved": False, "issues": gaps, "topic_requirements": requirements,
                "topic_coverage": [covered, len(items)]}
    student = await _student_review(state, requirements, scenes)
    if student["issues"]:
        return {"approved": False, "issues": student["issues"], "topic_requirements": requirements,
                "topic_coverage": [covered, len(items)], "student_review": student["summary"]}
    brief = f"Production scene limit: {limit}.\n"
    if requirements:
        brief += ("The topic explicitly requires these; never ask to remove or defer them, "
                  "shorten other material instead: " + "; ".join(requirements) + ".\n")
    target_duration = (state.get("outline") or {}).get("target_duration_seconds")
    if target_duration is not None:
        brief += f"Writer's target video duration: {target_duration} seconds.\n"
    report = await structured_call(
        planner_llm(),
        [
            ("system", prompt_override("producer", PRODUCER_SYSTEM_PROMPT)),
            ("human", brief + json.dumps(state["storyboard"], indent=2)),
        ],
        FeasibilityReport,
        project_id=state.get("project_id"),
    )
    logger.info("producer: approved=%s issues=%s", report.approved, len(report.issues))
    if state.get("project_id"):
        await publish(state["project_id"], {"type": "workflow", "agent": "Producer", "node": "review", "message": "Storyboard approved for production." if report.approved else f"Storyboard needs revision: {len(report.issues)} issue(s).", "details": {"approved": report.approved, "issues": report.issues}})
    return {"approved": report.approved, "issues": report.issues,
            "topic_requirements": requirements, "topic_coverage": [covered, len(items)],
            "student_review": student["summary"]}


async def _student_review(state: StudioState, requirements: list[str], scenes: list[dict]) -> dict:
    """Simulated learner pass. Returns revision issues and a summary for the eval."""
    settings = get_settings()
    if not settings.student_review_enabled or not scenes:
        return {"issues": [], "summary": None}
    from app.agents.llm import _groq

    model = (
        _groq(settings.student_model, 0.4, max_tokens=2048)
        if settings.student_model else planner_llm()
    )
    report = await structured_call(
        model,
        [("system", STUDENT_SYSTEM_PROMPT.format(audience=state.get("audience_level") or "beginner")),
         ("human", student_prompt(state.get("storyboard") or {}, requirements))],
        StudentReport,
        project_id=state.get("project_id"),
    )
    doubts = grounded_doubts(report, scenes)
    understood = sum(item.understood for item in report.understanding)
    summary = {"doubts": len(doubts), "raw_doubts": len(report.doubts),
               "understood": [understood, len(report.understanding)]}
    logger.info("student: %s grounded doubts, understood %s/%s", len(doubts), understood, len(report.understanding))
    if state.get("project_id"):
        await publish(state["project_id"], {"type": "workflow", "agent": "Student", "node": "student", "message": f"Student review: {len(doubts)} doubt(s), understood {understood}/{len(report.understanding)} requirements.", "details": {"doubts": [d.model_dump() for d in doubts], "understanding": [u.model_dump() for u in report.understanding]}})
    return {"issues": student_issues(report, scenes), "summary": summary}
