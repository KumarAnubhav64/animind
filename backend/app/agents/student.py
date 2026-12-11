"""Simulated student: reads the storyboard the way a learner would and reports
where it gets lost, before any scene is rendered.

The student sees only the narration and visual plan, never the research brief.
Every doubt must quote the scene that caused it; code drops doubts whose quote
isn't in that scene's narration, so vague or invented complaints never reach
the Director. The student also explains each topic requirement in its own
words, which gives a comprehension score for the evaluation.
"""

from pydantic import BaseModel, Field

from app.agents.coverage import RequirementCoverage, is_grounded

STUDENT_SYSTEM_PROMPT = """\
You are a curious {audience} student. You know everyday facts but nothing about \
this topic beyond what the storyboard tells you. Read the scenes in order, as if \
watching the video once.

1. Doubts: report at most 4 places where you would get lost: a term used before \
it is explained, a number that appears without saying where it came from, a skipped \
step, or a visual the narration relies on but never describes. For each, give the \
scene number, a 4 to 15 word quote copied exactly from that scene's narration, and \
the question you would ask. Do not report style preferences. Report none if the \
explanation is clear.
2. Understanding: for each listed requirement, explain in one sentence what you \
learned from the storyboard alone. Set understood to false if the storyboard did not \
teach it well enough for you to explain it.
"""


class Doubt(BaseModel):
    scene: int = Field(description="1-based scene number")
    quote: str = Field(description="Exact words copied from that scene's narration")
    question: str = Field(description="The question a learner would ask here")


class Understanding(BaseModel):
    requirement: str
    explanation: str = Field(description="One sentence in the student's own words")
    understood: bool


class StudentReport(BaseModel):
    doubts: list[Doubt] = Field(default_factory=list, max_length=4)
    understanding: list[Understanding] = Field(default_factory=list)


def student_prompt(storyboard: dict, requirements: list[str]) -> str:
    lines = ["Requirements to explain:"] + [f"- {text}" for text in requirements] + ["", "Storyboard:"]
    for index, scene in enumerate(storyboard.get("scenes", []), 1):
        lines.append(f"Scene {index} ({scene.get('title', '')})")
        lines.append(f"  Narration: {scene.get('narration', '')}")
        lines.append(f"  Visuals: {scene.get('visual_description', '')}")
    return "\n".join(lines)


def grounded_doubts(report: StudentReport, scenes: list[dict]) -> list[Doubt]:
    return [
        doubt for doubt in report.doubts
        if is_grounded(RequirementCoverage(requirement="", scene=doubt.scene, quote=doubt.quote), scenes)
    ]


def student_issues(report: StudentReport, scenes: list[dict]) -> list[str]:
    issues = [
        f"Student doubt in scene {doubt.scene} at '{doubt.quote}': {doubt.question} "
        "Answer it in the narration where it arises."
        for doubt in grounded_doubts(report, scenes)
    ]
    issues += [
        f"A student could not explain '{item.requirement}' from the storyboard. Teach it more clearly."
        for item in report.understanding if not item.understood
    ]
    return issues[:4]
