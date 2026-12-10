"""Turn math notation in narration into words a TTS voice reads correctly.

Only the audio uses this text. Captions keep the original symbols, so the
viewer reads ``A = P(1 + r)^n`` while hearing "A equals P times one plus r,
to the power of n".
"""

import re

_UNITS = [
    (r"kg\s*/\s*m\^?3|kg/m³", "kilograms per cubic metre"),
    (r"m\s*/\s*s\^?2|m/s²", "metres per second squared"),
    (r"m\s*/\s*s\b", "metres per second"),
    (r"km\s*/\s*h\b", "kilometres per hour"),
    (r"(?<=\d)\s*m\^?3\b|(?<=\d)\s*m³", " cubic metres"),
    (r"(?<=\d)\s*m\^?2\b|(?<=\d)\s*m²", " square metres"),
    (r"(?<=\d)\s*kg\b", " kilograms"),
    (r"(?<=\d)\s*N\b", " newtons"),
]
_COMMANDS = [
    (r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"\1 over \2"),
    (r"\\sqrt\{([^{}]+)\}", r"the square root of \1"),
    (r"\\mathrm\{([^{}]+)\}|\\text\{([^{}]+)\}", r"\1\2"),
    (r"\\times|×|\\cdot|·", " times "),
    (r"\\div|÷", " divided by "),
    (r"\\approx|≈", " is about "),
    (r"\\neq|≠", " is not equal to "),
    (r"\\le(?:q)?\b|≤", " is at most "),
    (r"\\ge(?:q)?\b|≥", " is at least "),
    (r"\\pi|π", " pi "),
    (r"\\theta|θ", " theta "),
    (r"\\Delta|Δ", " change in "),
    (r"√\s*(\w+)", r"the square root of \1"),
]
_POWERS = [
    (r"\^\{?2\}?|²", " squared"),
    (r"\^\{?3\}?|³", " cubed"),
    (r"\^\{([^{}]+)\}", r" to the power of \1"),
    (r"\^(\w+)", r" to the power of \1"),
]


def _money(match: re.Match) -> str:
    whole, cents = match[1].replace(",", ""), match[2]
    dollars = f"{whole} dollar" + ("" if whole == "1" else "s")
    if cents and int(cents):
        return f"{dollars} and {int(cents)} cent" + ("" if int(cents) == 1 else "s")
    return dollars


def speakable(text: str) -> str:
    """Return ``text`` with formulas, units and symbols spelled out for speech."""
    out = text.replace("$$", "")
    out = re.sub(r"\\?\$(\d[\d,]*)(?:\.(\d{1,2}))?(?!\d)", _money, out)
    out = re.sub(r"(?<!\\)\$", "", out)  # leftover $...$ math delimiters
    for pattern, words in _UNITS:
        out = re.sub(pattern, words, out)
    for pattern, words in _COMMANDS:
        out = re.sub(pattern, words, out)
    for pattern, words in _POWERS:
        out = re.sub(pattern, words, out)
    out = re.sub(r"(\d)\s*\\?%", r"\1 percent", out)
    out = re.sub(r"\s*=\s*", " equals ", out)
    out = re.sub(r"(?<=[\w)])\s*\+\s*(?=[\w(])", " plus ", out)
    out = re.sub(r"(?<=[\w)])\s+[-−]\s+(?=[\w(])", " minus ", out)
    out = re.sub(r"(?<=\d)\s*/\s*(?=\d)", " over ", out)
    out = re.sub(r"(?<=\d)\s*\*\s*(?=\d)", " times ", out)
    out = re.sub(r"(\w)\(", r"\1 times (", out)  # P(1 + r) -> P times (1 + r)
    out = re.sub(r"\\[A-Za-z]+|[{}\\]", " ", out)
    out = re.sub(r"[()]", ", ", out)
    out = re.sub(r"\s*,\s*(,\s*)+", ", ", out)
    out = re.sub(r"\s+([,.;:!?])", r"\1", out)
    out = re.sub(r",\s*([.;:!?])", r"\1", out)
    return re.sub(r"\s{2,}", " ", out).strip(" ,")
