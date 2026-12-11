"""Grounded topic-coverage check for a Director storyboard.

An LLM lists what the topic explicitly asks the video to show and, for each
request, quotes the narration that covers it. The quote is then checked
against the storyboard deterministically: a request counts as covered only
when the quoted words actually appear in the named scene's narration. The
model can't approve a storyboard by saying a requirement is covered when the
narration doesn't contain its quote.
"""

import re

from pydantic import BaseModel, Field

COVERAGE_SYSTEM_PROMPT = """\
You audit an educational video storyboard against the user's topic request.

1. List every concrete thing the topic EXPLICITLY asks the video to show, derive, \
compare or explain (for example "show the extra $1", "derive the year-three \
formula", "compare with simple interest"). Ignore general style requests such as \
"short" or "visual". Use at most 6 requirements, each under 12 words. If the topic \
only names a subject, list its single core question.
2. For each requirement, find the one scene whose narration covers it. Copy a short \
quote (4 to 15 consecutive words) from that scene's narration exactly as written. \
If no narration covers it, set scene to null and quote to "".
"""


class RequirementCoverage(BaseModel):
    requirement: str = Field(description="One explicit request from the topic")
    scene: int | None = Field(description="1-based scene number that covers it, or null")
    quote: str = Field(description="Exact words copied from that scene's narration, or empty")


class CoverageReport(BaseModel):
    requirements: list[RequirementCoverage] = Field(default_factory=list, max_length=6)


def _words(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+(?:[.,][0-9]+)*", text.lower()))


def is_grounded(item: RequirementCoverage, scenes: list[dict]) -> bool:
    if item.scene is None or not 1 <= item.scene <= len(scenes):
        return False
    quote = _words(item.quote)
    return len(quote.split()) >= 3 and quote in _words(scenes[item.scene - 1].get("narration", ""))


def coverage_prompt(topic: str, storyboard: dict, requirements: list[str] | None = None) -> str:
    lines = [f"Topic request: {topic}", ""]
    if requirements:
        lines += ["Requirements are fixed. Report exactly these, in this order, and skip step 1:"]
        lines += [f"{index}. {text}" for index, text in enumerate(requirements, 1)] + [""]
    lines.append("Storyboard narration:")
    for index, scene in enumerate(storyboard.get("scenes", []), 1):
        lines.append(f"Scene {index} ({scene.get('title', '')}): {scene.get('narration', '')}")
    return "\n".join(lines)


def align_requirements(report: CoverageReport, requirements: list[str] | None) -> list[RequirementCoverage]:
    """Pin the report to the frozen checklist so it can't drift between review rounds."""
    if not requirements:
        return list(report.requirements)
    found = list(report.requirements)
    return [
        RequirementCoverage(requirement=text, scene=found[i].scene, quote=found[i].quote)
        if i < len(found) else RequirementCoverage(requirement=text, scene=None, quote="")
        for i, text in enumerate(requirements)
    ]


def revision_issues(items: list[RequirementCoverage], scenes: list[dict]) -> list[str]:
    """Missing requests to add, plus the covered ones the Director must keep."""
    missing = [item for item in items if not is_grounded(item, scenes)]
    issues = [
        f"Add coverage: the topic asks to {item.requirement.rstrip('.')}, "
        "and no scene's narration covers it yet."
        for item in missing
    ][:4]
    if missing and (kept := [item.requirement for item in items if item not in missing]):
        issues.append("Keep the narration that already covers: " + "; ".join(kept) + ".")
    return issues
