"""Solve an exam-style physics question once, check the answers in code, and
turn the checked solution into a storyboard of board-style scenes.

The language model writes the solution: givens, the principle, the steps and
a formula for every answer. Code then evaluates each formula from the givens
and refuses an answer whose stated value disagrees, so a wrong number never
reaches the screen. Scenes are planned here, not by the director: each one
carries a ready incline-kit drawing, so layout and force directions are
deterministic.
"""
from __future__ import annotations

import ast
import logging
import math
import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from app.pipeline.kits.incline import Body, ForceKind, InclineSlots, rows
from app.schemas import ScenePlan, Storyboard

logger = logging.getLogger(__name__)

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Tex = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=110)]
Sentence = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=260)]

MAX_STEPS_PER_SCENE = 5
MAX_LINES_PER_SCENE = 6  # a long step renders on two lines
TOLERANCE = 0.01


class Given(BaseModel):
    symbol: str = Field(description="Python identifier used in formulas, e.g. m, R, theta, h, g")
    value: float
    unit: str = Field(description="SI unit, or 'deg' for an angle in degrees")
    tex: Tex = Field(description="LaTeX for the board, e.g. m = 2\\,\\text{kg}")


class Answer(BaseModel):
    name: Short = Field(description="What is asked, e.g. 'acceleration of the cylinder'")
    formula: str = Field(description="Arithmetic in the given symbols that computes this answer, "
                                     "e.g. g*sin(theta)/(1 + 1/2). Angles given in deg are radians here.")
    value: float = Field(description="The numeric answer in SI units")
    unit: str
    tex: Tex = Field(description="The boxed answer line, e.g. a = \\tfrac{10}{3}\\,\\text{m/s}^2")
    say: Sentence = Field(description="One spoken sentence stating this answer")


class Step(BaseModel):
    tex: Tex = Field(description="One equation on the board")
    say: Sentence = Field(description="One spoken sentence explaining this line")


class ForceDraw(BaseModel):
    kind: ForceKind
    label: Tex
    say: Sentence = Field(description="One spoken sentence naming this force and its direction")


class Diagram(BaseModel):
    angle_deg: int = Field(ge=10, le=60)
    body: Body
    body_label: Tex | None = None
    angle_label: Tex = "\\theta"
    height_label: Tex | None = None
    rolls: bool = Field(description="True if the body moves down the slope in the question")
    forces: list[ForceDraw] = Field(min_length=1, max_length=5)


class SolvedQuestion(BaseModel):
    title: Short = Field(description="Video title, at most 6 words")
    kind: Literal["incline", "other"] = Field(
        description="incline when the question is a body on an inclined plane, else other")
    question_say: list[Sentence] = Field(min_length=2, max_length=4,
                                         description="Spoken restatement of the question, one sentence each")
    givens: list[Given] = Field(min_length=1, max_length=6)
    diagram: Diagram | None = Field(default=None, description="Required when kind is incline")
    principle_say: Sentence = Field(description="One sentence naming the method, e.g. torque about the centre")
    steps: list[Step] = Field(min_length=2, max_length=10)
    answers: list[Answer] = Field(min_length=1, max_length=4)


SOLVER_SYSTEM_PROMPT = """You are an expert JEE physics teacher. Solve the question exactly and
plan how to show the solution on a board.

Rules:
- Use the values given in the question. If g is not given, use g = 9.8 m/s^2; if the question
  says g = 10, use 10. List every value you use in givens with a short Python symbol.
- Angles: give them in degrees with unit "deg". In formulas they are already in radians, so
  write sin(theta), never sin(theta*pi/180).
- Each answer needs a formula using only the given symbols, numbers, + - * / **, and
  sin cos tan sqrt asin acos atan exp log pi. The formula must compute the value you state.
- steps: the working, one short equation per step, in order, ending at the answers. Every tex
  is plain LaTeX math (no $ signs, no \\begin, no \\text with long sentences). Keep each step
  short: at most two = signs; put a numeric substitution in its own step.
- diagram.body_label is a short symbol for the body such as "m" or "M", never a description.
- Every say field is exactly one spoken sentence ending with a full stop, with no
  abbreviations and no symbols a voice cannot read; write "m per second squared".
- For a body on an incline, fill diagram: the forces on the body (weight, normal, friction
  with the correct direction: friction_up when it opposes sliding or provides rolling torque
  for a body moving down, friction_down otherwise; add weight_along or weight_perp only if
  the solution uses them). Use body cylinder, disc, sphere, ring or block as in the question.
"""


class SolveError(ValueError):
    pass


# ---------------------------------------------------------------- checking

_FUNCTIONS = {name: getattr(math, name) for name in
              ("sin", "cos", "tan", "sqrt", "asin", "acos", "atan", "exp", "log")}
_CONSTANTS = {"pi": math.pi, "e": math.e}


def evaluate(formula: str, values: dict[str, float]) -> float:
    """Evaluate plain arithmetic safely: numbers, known names, + - * / ** and
    the math functions above. Anything else is rejected."""
    tree = ast.parse(formula.replace("^", "**"), mode="eval")

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in values:
                return values[node.id]
            if node.id in _CONSTANTS:
                return _CONSTANTS[node.id]
            raise SolveError(f"unknown symbol {node.id!r} in formula {formula!r}")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = walk(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp):
            left, right = walk(node.left), walk(node.right)
            operations = {ast.Add: lambda: left + right, ast.Sub: lambda: left - right,
                          ast.Mult: lambda: left * right, ast.Div: lambda: left / right,
                          ast.Pow: lambda: left ** right}
            for kind, apply in operations.items():
                if isinstance(node.op, kind):
                    return apply()
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in _FUNCTIONS and len(node.args) == 1 and not node.keywords):
            return _FUNCTIONS[node.func.id](walk(node.args[0]))
        raise SolveError(f"formula {formula!r} uses something other than plain arithmetic")

    return float(walk(tree))


def check_answers(solution: SolvedQuestion) -> list[str]:
    """Problems with the solution's answers; empty when every answer checks out."""
    values = {}
    for given in solution.givens:
        if not given.symbol.isidentifier():
            return [f"given symbol {given.symbol!r} is not a valid identifier"]
        degrees = given.unit.strip().lower() in {"deg", "degree", "degrees", "°"}
        values[given.symbol] = math.radians(given.value) if degrees else given.value
    problems = []
    for answer in solution.answers:
        try:
            computed = evaluate(answer.formula, values)
        except (SolveError, SyntaxError, ZeroDivisionError, ValueError, OverflowError) as error:
            problems.append(f"{answer.name}: {error}")
            continue
        if not math.isclose(computed, answer.value, rel_tol=TOLERANCE, abs_tol=1e-9):
            problems.append(f"{answer.name}: the formula {answer.formula} gives {computed:.6g}, "
                            f"but the stated value is {answer.value:.6g}")
    if solution.kind == "incline" and solution.diagram is None:
        problems.append("kind is incline, so fill diagram")
    return problems


# ---------------------------------------------------------------- storyboard

def _sentence(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if text.endswith((".", "!", "?")) else text + "."


def _scene(title: str, sentences: list[str], visual: str, draft: dict | None) -> ScenePlan:
    return ScenePlan(title=title, narration=" ".join(_sentence(s) for s in sentences),
                     visual_description=visual, kit_draft=draft)


def _incline_slots(diagram: Diagram, **extra) -> dict:
    slots = {"angle_deg": diagram.angle_deg, "body": diagram.body, "angle_label": diagram.angle_label}
    if diagram.body_label:
        slots["body_label"] = diagram.body_label
    if diagram.height_label:
        slots["height_label"] = diagram.height_label
    slots.update(extra)
    InclineSlots.model_validate(slots)  # fail here, not at render time
    return slots


def _cues(items: int, sentences: int, lead: int = 1) -> list[int] | None:
    """Spread kit reveals over narration sentences in order: the first `lead`
    reveals go with sentence 1, the rest one per following sentence."""
    if sentences < 1:
        return None
    order = [1] * min(lead, items)
    order += [min(sentences, 2 + index) for index in range(items - len(order))]
    return order


def _chunk_steps(steps: list[Step]) -> list[list[Step]]:
    """Split the working into scenes that each fit the panel, as evenly as possible
    (so the last scene is not a lone step)."""
    heights = [rows(step.tex) for step in steps]

    def greedy(cap: int) -> list[list[Step]]:
        chunks: list[list[Step]] = [[]]
        lines = 0
        for step, height in zip(steps, heights):
            if chunks[-1] and (len(chunks[-1]) >= MAX_STEPS_PER_SCENE or lines + height > cap):
                chunks.append([])
                lines = 0
            chunks[-1].append(step)
            lines += height
        return chunks

    count = len(greedy(MAX_LINES_PER_SCENE))
    low = max(math.ceil(sum(heights) / count), math.ceil(max(heights, default=1)))
    for cap in range(low, MAX_LINES_PER_SCENE + 1):
        chunks = greedy(cap)
        if len(chunks) == count:
            return chunks
    return greedy(MAX_LINES_PER_SCENE)


def build_storyboard(solution: SolvedQuestion) -> Storyboard:
    """Question, forces, working (split across scenes when long), answer."""
    givens = [given.tex for given in solution.givens][:6]
    forces = [{"kind": f.kind, "label": f.label} for f in solution.diagram.forces] if solution.diagram else []
    scenes = []

    if solution.diagram:
        d = solution.diagram
        question = _incline_slots(d, roll=d.rolls, steps=givens)
        items = 1 + int(d.rolls) + len(givens)
        scenes.append(_scene("The question", solution.question_say,
                             "The incline and the body, with the given values listed on the right.",
                             {"kit": "incline", "slots": question,
                              "cue_order": _cues(items, len(solution.question_say), 1 + int(d.rolls))}))
        fbd_say = [solution.principle_say, *[f.say for f in d.forces]][:6]
        scenes.append(_scene("Forces on the body", fbd_say,
                             "Free-body diagram: each force drawn on the body as it is named.",
                             {"kit": "incline", "slots": _incline_slots(d, forces=forces),
                              "cue_order": _cues(1 + len(forces), len(fbd_say), 2)}))
    steps = solution.steps
    chunks = _chunk_steps(steps)
    for number, chunk in enumerate(chunks, 1):
        title = "Solving" if len(chunks) == 1 else f"Solving, part {number}"
        say = [step.say for step in chunk]
        if solution.diagram:
            slots = _incline_slots(solution.diagram, forces=forces, steps=[step.tex for step in chunk])
            items = 1 + len(forces) + len(chunk)
            draft = {"kit": "incline", "slots": slots,
                     "cue_order": [1] * (1 + len(forces)) + [min(len(say), i + 1) for i in range(len(chunk))]}
        else:
            draft = None
        visual = "The working, one equation per line: " + "; ".join(step.tex for step in chunk)
        scenes.append(_scene(title, say, visual, draft))

    answer_say = [answer.say for answer in solution.answers][:6]
    answer_lines = [answer.tex for answer in solution.answers]
    if solution.diagram:
        boxed, others = answer_lines[-1], answer_lines[:-1]
        slots = _incline_slots(solution.diagram, forces=forces, steps=others, answer=boxed)
        draft = {"kit": "incline", "slots": slots,
                 "cue_order": [1] * (1 + len(forces)) + [min(len(answer_say), i + 1)
                                                         for i in range(len(others) + 1)]}
    else:
        draft = None
    scenes.append(_scene("The answer", answer_say,
                         "The final answers, boxed: " + "; ".join(answer_lines), draft))
    for scene in scenes:
        if scene.kit_draft and scene.kit_draft.get("cue_order"):
            from app.pipeline.kits.draft import KitDraft
            from app.pipeline.kits.registry import get_kit

            kit = get_kit("incline")
            items = kit.outline("diagram", kit.Slots.model_validate(scene.kit_draft["slots"])).items
            order = scene.kit_draft["cue_order"]
            if len(order) != len(items) or order != sorted(order) or order[0] != 1:
                scene.kit_draft["cue_order"] = None
            KitDraft.model_validate(scene.kit_draft)
    return Storyboard(title=solution.title, scenes=scenes)


async def solve_question(question: str, *, project_id: str | None = None, attempts: int = 3) -> SolvedQuestion:
    """Ask for a solution until every answer's formula reproduces its value."""
    from app.agents.llm import planner_llm
    from app.agents.structured import structured_call

    feedback = ""
    problems: list[str] = []
    for attempt in range(attempts):
        try:
            solution = await structured_call(
                planner_llm(), [("system", SOLVER_SYSTEM_PROMPT), ("human", f"Question:\n{question}{feedback}")],
                SolvedQuestion, project_id=project_id,
            )
        except ValidationError as error:
            problems = [str(error).splitlines()[0]]
        else:
            problems = check_answers(solution)
            if not problems:
                return solution
        logger.warning("question solver attempt %d rejected: %s", attempt + 1, "; ".join(problems))
        feedback = ("\n\nYour previous solution was rejected by the answer check:\n- " + "\n- ".join(problems)
                    + "\nRe-solve carefully and make every formula compute its stated value.")
    raise SolveError("could not verify the solution: " + "; ".join(problems))
