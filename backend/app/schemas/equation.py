"""Director-authored equations and semantic camera directions."""

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

_MATH_COMMANDS = frozenset("""
    frac sqrt cdot times div pm approx neq le leq ge geq left right
    sin cos tan log ln exp sum prod int lim infty pi theta alpha beta gamma
    delta Delta lambda mu sigma Sigma omega vec hat binom
    quad qquad text mathrm mathbf boldsymbol cdots ldots dots to rightarrow Rightarrow
    leftarrow implies overline underbrace overbrace bar tilde prime circ degree percent
""".split())
_COMMAND = re.compile(r"\\([A-Za-z]+|[%$ ,!;])")
_MATH_CHARACTERS = re.compile(r"[A-Za-z0-9+\-*/=(),.\[\]{}_^<> |]*")


def _validate_tex(value: str) -> str:
    for match in _COMMAND.finditer(value):
        command = match[1]
        if command.isalpha() and command not in _MATH_COMMANDS:
            raise ValueError(f"Unsupported math command: {command}")
    if not _MATH_CHARACTERS.fullmatch(_COMMAND.sub("", value)):
        raise ValueError("Use math symbols and supported LaTeX commands")
    depth = 0
    for char in value:
        if char == "{":
            depth += 1
        if char == "}":
            depth -= 1
        if depth < 0:
            break
    if depth:
        raise ValueError("LaTeX braces must balance within each term")
    return value


_UNICODE_MATH = {"×": r"\times", "÷": r"\div", "≈": r"\approx", "≤": r"\le", "≥": r"\ge", "−": "-", "·": r"\cdot"}


def _normalize_tex(value):
    """Accept common model habits: $...$ delimiters, currency signs and Unicode operators."""
    if not isinstance(value, str):
        return value
    value = value.strip()
    if len(value) > 2 and value.startswith("$") and value.endswith("$") and value.count("$") == 2:
        value = value[1:-1]
    value = re.sub(r"(?<!\\)\$", r"\\$", value)
    for char, tex in _UNICODE_MATH.items():
        value = value.replace(char, tex)
    return value


TexTerm = Annotated[str, BeforeValidator(_normalize_tex),
                    StringConstraints(strip_whitespace=True, min_length=1, max_length=48),
                    AfterValidator(_validate_tex)]


class EquationShot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms: list[TexTerm] = Field(min_length=1, max_length=12)
    caption: str = Field(min_length=1, max_length=54)
    camera: Literal["wide", "close_up", "pan"] = "wide"
    emphasis: int | None = Field(default=None, ge=1, le=12, description="One-based term to highlight")


EquationShots = Annotated[list[EquationShot], Field(min_length=2, max_length=5)]


def shot_camera(shot: EquationShot) -> str:
    """Focus a highlighted term in a wide shot, preserving explicitly directed motion."""
    if shot.camera == "wide" and shot.emphasis and shot.emphasis <= len(shot.terms):
        return "close_up"
    return shot.camera


_DANGLING = re.compile(r"(=|\\approx|\\times|\\cdot|\\div|[+\-*/]|\\quad|\\to|\\Rightarrow)\s*$")


def unfinished_shots(storyboard: dict) -> list[str]:
    """Shots whose equation stops on an operator, e.g. '... 9.8 m/s^2 =' with no result."""
    issues = []
    for number, scene in enumerate(storyboard.get("scenes", []), 1):
        for index, shot in enumerate(scene.get("equation_shots") or [], 1):
            text = " ".join(shot.get("terms") or [])
            if _DANGLING.search(text):
                issues.append(
                    f"Scene {number}, equation shot {index} ends with an operator ('{text[-24:]}'). "
                    "Finish it with its result in the same shot, or split a long chain into two shots."
                )
    return issues


_NUMBER = r"\$?\d[\d,]*(?:\.\d+)?%?"
_OPERATOR = r"(?:times|multiplied by|divided by|plus|minus|equals|is|gives|=|×|\*|\+|÷|/)"
_CALCULATION = re.compile(rf"{_NUMBER}\s*{_OPERATOR}\s*{_NUMBER}(?:\s*{_OPERATOR}\s*{_NUMBER})+", re.IGNORECASE)
_SPOKEN_CUE = re.compile(r"%|percent|times|multipl|divid|plus|minus|×|÷|=|\*", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def _spoken_calculation(narration: str) -> str | None:
    """A sentence that works through arithmetic aloud: at least three numbers and
    an arithmetic cue ("10% of $100 is $10", "multiply $110 by 1.10 to reach $121")."""
    if match := _CALCULATION.search(narration):
        return match[0]
    for sentence in _SENTENCE.split(narration):
        if len(re.findall(_NUMBER, sentence)) >= 3 and _SPOKEN_CUE.search(sentence):
            return sentence.strip()[:90]
    return None


def unshown_calculations(storyboard: dict) -> list[str]:
    """Scenes whose narration works through a calculation without equation shots.

    The visual brief does not count: Kits ignore it and a drawn caption is not a
    derivation, so only equation_shots put the spoken steps on screen."""
    issues = []
    for number, scene in enumerate(storyboard.get("scenes", []), 1):
        if scene.get("equation_shots"):
            continue
        if spoken := _spoken_calculation(scene.get("narration") or ""):
            issues.append(
                f"Scene {number} narrates the calculation '{spoken}' but never shows it. "
                "Add equation_shots so viewers see each step as it is spoken."
            )
    return issues
