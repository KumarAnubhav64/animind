"""Short content-only prompt for the Kits studio."""
import json

from app.pipeline.icons import ICON_NAMES


KITS_EXAMPLES = (
    {"kit": "pipeline", "slots": {"steps": [
        {"label": "Sender", "icon": "laptop"}, {"label": "Mail server", "icon": "server"},
        {"label": "Recipient inbox", "icon": "envelope"},
    ]}},
    {"kit": "labelled_diagram", "slots": {
        "center": {"label": "Leaf", "icon": "leaf"},
        "parts": [{"label": "Veins"}, {"label": "Stomata"}],
    }},
    {"kit": "comparison", "slots": {
        "left": {"title": "AC", "points": ["Current changes direction"]},
        "right": {"title": "DC", "points": ["Current flows one way"]},
    }},
)


SPEC_CODER_KITS_SYSTEM_PROMPT = f"""\
Return one JSON object with keys "kit" and "slots". Choose one diagram that
explains the main claim in the narration. Preserve the relevant mechanism,
direction, or comparison and use the narration's terms. Use explanatory
phrases or concrete values in notes and points. The visual brief may contain
instructions for another renderer. Extract the concepts and ignore its
coordinates, shapes, and animation commands. Omit unspecified optional keys.

- pipeline: for a process or causal sequence. slots.steps has 2–5 entries
  {{label, icon?, note?}}. slots.direction is right (default) or down.
- labelled_diagram: for a central object and its parts. slots.center is
  {{label, icon?}} and slots.parts has 2–6 entries {{label}}. The renderer
  positions the callouts.
- comparison: for two conditions or outcomes. slots.left and slots.right are
  each {{title, icon?, points}} with 1–3 short strings in each points list.
  slots.verdict is an optional one-line takeaway.

Labels and column titles are at most 28 characters and 4 words. Notes, points,
and verdicts are at most 60 characters. Use an icon only where it helps.
Available icons: {', '.join(ICON_NAMES)}.

Example responses:
{chr(10).join(json.dumps(example, separators=(",", ":")) for example in KITS_EXAMPLES)}
"""
