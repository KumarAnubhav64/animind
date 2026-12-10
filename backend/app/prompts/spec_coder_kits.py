"""Short content-only prompt for the Kits studio."""
import json

from app.pipeline.icons import ICON_NAMES


KITS_EXAMPLES = (
    {"kit": "vector", "slots": {"x": 3, "y": 4}},
    {"kit": "binary_search", "slots": {
        "values": [3, 7, 11, 15, 19, 23, 27, 31, 35], "target": 23,
    }},
    {"kit": "pipeline", "slots": {"steps": [
        {"label": "Sender", "icon": "laptop"}, {"label": "Mail server", "icon": "server"},
        {"label": "Recipient inbox", "icon": "envelope"},
    ]}},
    {"kit": "labelled_diagram", "slots": {
        "center": {"label": "Leaf", "icon": "leaf"},
        "parts": [{"label": "Veins"}, {"label": "Stomata"}],
    }},
    {"kit": "plot", "slots": {
        "x_label": "Depth (m)", "y_label": "Gauge pressure (kPa)",
        "curves": [{"expr": "9.8*x", "label": "Water pressure"}],
        "x_range": [0, 4, 1], "y_range": [0, 40, 10],
        "marks": [{"x": 1, "label": "9.8 kPa"}, {"x": 3, "label": "29.4 kPa"}],
    }},
    {"kit": "force_diagram", "slots": {
        "body": {"label": "Floating boat", "icon": "boat"}, "fluid": "Water",
        "forces": [{"label": "Buoyant force", "direction": "up", "magnitude": 2},
                   {"label": "Weight", "direction": "down", "magnitude": 2}],
    }},
    {"kit": "comparison", "slots": {
        "left": {"title": "AC", "points": ["Current changes direction"]},
        "right": {"title": "DC", "points": ["Current flows one way"]},
    }},
)


SPEC_CODER_KITS_SYSTEM_PROMPT = f"""\
Return one JSON object with keys "kit" and "slots". Include "cue_order" only
when narration cues and mapping instructions are supplied. Choose one diagram that
explains the main claim in the narration. Preserve the relevant mechanism,
direction, or comparison and use the narration's terms. Use explanatory
phrases or concrete values in notes and points. The visual brief may contain
instructions for another renderer. Extract the concepts and ignore its
coordinates, shapes, and animation commands. Omit unspecified optional keys.

- vector: first choice for explaining a coordinate vector, its direction, or
  magnitude. Use slots.x and slots.y, integers from -12 to 12 with at least
  one nonzero component. The kit draws the exact origin-to-tip arrow and
  computes its length. Preserve the components given in the narration.
- binary_search: first choice for a worked binary-search example. Use only
  values (a sorted array of 1–15 integers between -9999 and 9999) and target
  (an integer). Preserve the exact given values and target. The renderer
  computes the midpoints, decisions, and highlighted ranges.
- plot: first choice when the key claim is how a quantity changes with
  another, including proportional or linear increases. Use x_label, y_label,
  curves (1–2 entries {{expr, label}}), x_range and y_range ([min,max,step],
  1–10 intervals), and optional marks (0–3 entries {{x,label}} on curve 1).
  Expressions use x, numeric constants, arithmetic, and sin/cos/tan/exp/log/sqrt.
  Choose an axis range containing the curve. Include units for a physical
  example. For pressure vs depth, plot water's gauge pressure from zero at
  the surface, with about 9.8 kPa of additional pressure per metre.
- force_diagram: first choice when the key claim is the direction or balance
  of forces on one body. Use body {{label, icon?}}, forces (1–4 entries
  {{label,direction,magnitude}}), and optional fluid (label) or ground (bool).
  Use up/down/left/right, once per direction, and magnitude 1, 2, or 3 for
  relative arrow lengths. Equal opposing forces need equal magnitudes. For
  a scene contrasting two distinct bodies, prioritize the key force balance
  when it explains the mechanism, or use comparison for the contrast.
- pipeline: for a process or causal sequence. slots.steps has 2–5 entries
  {{label, icon?, note?}}. slots.direction is right (default) or down.
- labelled_diagram: for a central object and its parts. slots.center is
  {{label, icon?}} and slots.parts has 2–6 entries {{label}}. The renderer
  positions the callouts.
- comparison: for two conditions or outcomes. slots.left and slots.right are
  each {{title, icon?, points}} with 1–3 short strings in each points list.
  slots.verdict is an optional one-line takeaway.

Optional "focus": a list of at most 2 kit items to zoom in on as they appear,
for a small detail the narration dwells on (one force, one plot mark, one step).
The camera returns to the full view before the next item appears. Item names:
force_diagram body, force1..force4 (in slots order); plot axes, curve1, curve2,
mark1..mark3; pipeline step1..step5; labelled_diagram center, part1..part6;
comparison left, right. Omit focus when the whole diagram matters equally.

Labels and column titles are at most 28 characters and 4 words. Notes, points,
and verdicts are at most 60 characters. Use an icon only where it helps.
Available icons: {', '.join(ICON_NAMES)}.

Example responses:
{chr(10).join(json.dumps(example, separators=(",", ":")) for example in KITS_EXAMPLES)}
"""
