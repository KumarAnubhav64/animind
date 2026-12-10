"""Local Tabler icon catalogue shared by the compiler and safe fallback."""
from pathlib import Path
import re

ICONS_DIR = Path(__file__).resolve().parents[2] / "assets" / "icons"
ICON_NAMES = tuple(sorted(path.stem for path in ICONS_DIR.glob("*.svg")))
_SYNONYMS = {
    "boat": ("ship", "sailboat"),
    "droplet": ("water drop",),
    "envelope": ("mail", "letter", "email", "e-mail"),
    "gear": ("cog",),
    "globe": ("earth", "world"),
    "leaf": ("leaves",),
    "phone": ("mobile phone", "smartphone"),
    "plane": ("airplane", "aeroplane"),
    "router": ("network",),
    "users": ("people",),
}


def _normalize(name: str) -> str:
    return " ".join(name.casefold().split())


_NAMES = {
    alias: name for name in ICON_NAMES for alias in (name, *_SYNONYMS.get(name, ()))
}
_WORDS = re.compile(
    r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(_NAMES, key=lambda n: (-len(n), n)))) + r")(?!\w)"
) if _NAMES else None


def resolve_icon(name: str | None) -> str | None:
    return _NAMES.get(_normalize(name)) if name else None


def icon_path(name: str) -> Path | None:
    canonical = resolve_icon(name)
    return ICONS_DIR / f"{canonical}.svg" if canonical else None


def match_icon(text: str) -> str | None:
    match = _WORDS.search(_normalize(text)) if _WORDS else None
    return _NAMES[match[0]] if match else None
