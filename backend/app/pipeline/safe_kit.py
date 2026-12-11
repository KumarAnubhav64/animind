"""Build a readable deterministic fallback from the storyboard text."""
import re
from textwrap import shorten

from app.pipeline.icons import match_icon
from app.schemas.spec import SceneSpecV2


def _clip(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= 60:
        return text
    return shorten(text, width=60, placeholder="…") if " " in text[:59] else text[:59] + "…"


def build_safe_kit_spec(title: str, narration: str, visual_description: str) -> SceneSpecV2:
    heading = _clip(title) or "Key points"
    sentences = re.split(r"(?<=[.!?])\s+", narration.strip())
    lines = [
        clipped for sentence in sentences
        if (clipped := _clip(re.split(r"[,;:—]", sentence, maxsplit=1)[0]))
    ][:3]
    if not lines:
        lines = [_clip(visual_description) or heading]
    return SceneSpecV2.model_validate({
        "title": heading,
        "layout": {"regions": [{"name": "full", "area": "full", "at": [0, -0.15]}]},
        "beats": [{"description": "Show the key points from the narration", "actions": [
            {"op": "set_title", "text": heading},
            {"op": "use_kit", "id": "summary", "kit": "key_points", "region": "full",
             "slots": {"heading": heading, "lines": lines, "icon": match_icon(f"{title} {narration}")}},
            {"op": "wait", "seconds": 1},
        ]}],
    })
