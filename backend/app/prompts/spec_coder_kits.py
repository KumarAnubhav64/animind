"""Prompt for compact kit scenes on the structured-output model."""
import json

from app.pipeline.icons import ICON_NAMES
from app.pipeline.kits.registry import visible_kits
from app.prompts.spec_coder_v2 import _V2_VOCABULARY


def _example(title: str, kit: str, slots: dict, first_item: str) -> dict:
    return {
        "title": title,
        "layout": {"regions": [{"name": "full", "area": "full", "at": [0, -0.15]}]},
        "beats": [
            {"description": "Introduce the diagram", "actions": [
                {"op": "use_kit", "id": "diagram", "kit": kit, "region": "full",
                 "slots": slots, "items": [first_item]},
            ]},
            {"description": "Complete the diagram", "actions": [
                {"op": "reveal", "target": "diagram", "items": ["all"]},
                {"op": "wait", "seconds": 1},
            ]},
        ],
    }


KITS_EXAMPLES = (
    _example("How email gets delivered", "pipeline", {"steps": [
        {"label": "Sender", "icon": "laptop"}, {"label": "Mail server", "icon": "server"},
        {"label": "Recipient inbox", "icon": "envelope"},
    ]}, "step1"),
    _example("Parts of a floating boat", "labelled_diagram", {
        "center": {"label": "Boat", "icon": "boat"},
        "parts": [{"label": "Hull", "side": "left"}, {"label": "Waterline", "side": "right"}],
    }, "center"),
    _example("Alternating and direct current", "comparison", {
        "left": {"title": "AC", "points": ["Current changes direction"]},
        "right": {"title": "DC", "points": ["Current flows one way"]},
    }, "left"),
)


def _catalogue() -> str:
    def concise(value):
        if isinstance(value, dict):
            return {k: concise(v) for k, v in value.items()
                    if k not in ("title", "description", "additionalProperties")}
        if isinstance(value, list):
            return [concise(item) for item in value]
        return value

    return "\n".join(
        f"- {kit.name}: {kit.use_when}. Slots: "
        + json.dumps(concise(kit.Slots.model_json_schema()), separators=(",", ":"))
        for kit in visible_kits()
    )


SPEC_CODER_KITS_SYSTEM_PROMPT = f"""\
Write one short declarative SceneSpec v2 JSON for the scene's narration. Prefer
a diagram kit when it fits the concept. Use the narration's own terms in labels:
1–28 characters, at most 4 words. Use a familiar icon when it adds meaning.
Place the main kit in region "full", or reserve "left" and "right" for side by
side content. List the named regions with an explicit at:[x,y]. The kit itself
measures and positions every child. Render one clearly readable diagram at a
time. Clear old content before putting a new kit in the same region.
A use_kit action needs a unique id with no dots, a kit name, and a slots object.
Omit items to reveal everything, or list item ids to reveal an opening subset.
Use reveal with target set to the kit id and items set to later item ids or
["all"]. Reveal in order. Use the same kit across beats when the narration
adds to that diagram. Include only necessary actions and omit unused fields.

Available kits:
{_catalogue()}

Icon names: {', '.join(ICON_NAMES)}.

Free v2 content is also available. Attach a visible label to each filled shape
or asset. Mark genuinely decorative elements with role: "decor".
{_V2_VOCABULARY}

Complete examples:
{chr(10).join(json.dumps(example, separators=(",", ":")) for example in KITS_EXAMPLES)}
"""
