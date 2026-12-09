"""SpecCoder instructions and examples for the SceneSpecV2 vocabulary."""

from app.prompts.spec_coder import SPEC_CODER_SYSTEM_PROMPT

_V2_VOCABULARY = """\
SceneSpec v2 adds the vocabulary below. Follow the v2 rules when an inherited
instruction covers the same object. Keep content within x ∈ [-6.75, 6.75] and
y ∈ [-2.5, 2.2], with at least 0.2 units between unrelated objects. Region
anchors and explicit at:[x,y] specify exact positions. Give hero objects an
explicit size.

| Capability | Spec form | Result |
| --- | --- | --- |
| Sized shapes | add_shape with shape: "rect", width, height (positive frame units) | Rectangle at the requested size |
| Fill | fill (palette color), fill_opacity (0–1, defaults to 0.85 with fill) | Solid or translucent interior |
| Lines, polylines, polygons | add_shape with shape: "line", "polyline", or "polygon"; points: [[x,y], ...] relative to its anchor | Line or polyline with at least two points; polygon with at least three |
| Groups and containers | add_group with id, children: [ids] defined earlier, optional container: true | Group that can move or animate together, with an optional rounded box |
| Bound connectors | connect with id, from, to, from_anchor, to_anchor (top, bottom, left, right, center), optional style (arrow, line, double) | Connector follows its endpoints when they move |
| Relational labels | label with id, text, target, relation (inside, above, below, left, right) | Text placed using the target's bounds |

Prefer rect with explicit width and height and fill for physical objects
represented by simple geometry, such as tanks, hulls and crates. Use named
assets when the recognizable silhouette of an object matters.
Every arrow that refers to an object must use connect with explicit from_anchor
and to_anchor on previously defined objects. Use an arrow shape for a standalone
direction indicator. Labels use relation on a named target. Leave at unset so
the compiler can place the label relative to its target.

Water tank — GOOD: filled water and hull rectangles, connect from: hull with
from_anchor: bottom to the buoyancy label above it. BAD: outline squares and a
freestanding arrow away from the hull.
Force diagram — GOOD: connect the crate's right anchor to the pull point, label
the crate with relation: inside and the arrow with relation: above. BAD: a loose
arrow and text at fixed coordinates.
"""

SPEC_CODER_V2_EXAMPLES = (
    {
        "name": "Buoyancy in a water tank",
        "good": """\
{
  "title": "Buoyancy in a water tank",
  "layout": {"regions": [{"name": "tank_area", "area": "bottom", "at": [0, -1.4]}]},
  "beats": [
    {"description": "Introduce the filled tank", "actions": [
      {"op": "set_title", "text": "Buoyancy in a water tank"},
      {"op": "add_shape", "id": "water", "shape": "rect", "region": "tank_area", "width": 5.6, "height": 1.8, "color": "blue", "fill": "blue", "fill_opacity": 0.65}
    ]},
    {"description": "Place the hull across the waterline", "actions": [
      {"op": "add_shape", "id": "hull", "shape": "rect", "at": [0, -0.1], "width": 2.6, "height": 0.95, "color": "grey", "fill": "grey"}
    ]},
    {"description": "Show the upward force from the hull's submerged bottom", "actions": [
      {"op": "label", "id": "force", "target": "hull", "relation": "above", "text": "Buoyant force"},
      {"op": "connect", "id": "lift", "from": "hull", "from_anchor": "bottom", "to": "force", "to_anchor": "bottom", "style": "arrow", "color": "yellow"}
    ]},
    {"description": "Emphasize the origin of buoyancy", "actions": [
      {"op": "animate", "target": "lift", "anim": "indicate"},
      {"op": "wait", "seconds": 1}
    ]}
  ]
}""",
        "bad": """\
{
  "title": "Buoyancy in a water tank",
  "layout": {"regions": [{"name": "tank_area", "area": "bottom", "at": [0, -1.4]}]},
  "beats": [
    {"description": "Introduce the tank", "actions": [
      {"op": "set_title", "text": "Buoyancy in a water tank"},
      {"op": "add_shape", "id": "water", "shape": "square", "region": "tank_area", "color": "blue"}
    ]},
    {"description": "Show a hull", "actions": [
      {"op": "add_shape", "id": "hull", "shape": "square", "at": [0, -0.1], "color": "grey"}
    ]},
    {"description": "Show an upward arrow", "actions": [
      {"op": "add_shape", "id": "lift", "shape": "arrow", "at": [2, 0.5], "direction": "up", "color": "yellow"},
      {"op": "add_text", "id": "force", "at": [2, 1.4], "text": "Buoyant force"}
    ]},
    {"description": "Hold the diagram", "actions": [{"op": "wait", "seconds": 1}]}
  ]
}""",
        "reason": "Outline squares leave the waterline unclear. The loose arrow and text cannot follow the hull.",
    },
    {
        "name": "Pulling a crate",
        "good": """\
{
  "title": "Pulling a crate",
  "layout": {"regions": [
    {"name": "crate_area", "area": "left", "at": [-2.5, -0.5]},
    {"name": "pull_area", "area": "right", "at": [2.5, -0.5]}
  ]},
  "beats": [
    {"description": "Identify the crate", "actions": [
      {"op": "set_title", "text": "Pulling a crate"},
      {"op": "add_shape", "id": "crate", "shape": "rect", "width": 2.6, "height": 1.6, "fill": "blue", "region": "crate_area"},
      {"op": "label", "id": "crate_name", "target": "crate", "relation": "inside", "text": "Crate"}
    ]},
    {"description": "Mark the pull direction", "actions": [
      {"op": "add_shape", "id": "pull_point", "shape": "dot", "region": "pull_area", "color": "yellow"}
    ]},
    {"description": "Connect and label the force", "actions": [
      {"op": "connect", "id": "pull", "from": "crate", "from_anchor": "right", "to": "pull_point", "to_anchor": "left", "style": "arrow", "color": "yellow"},
      {"op": "label", "id": "pull_name", "target": "pull", "relation": "above", "text": "Applied force", "color": "yellow"}
    ]},
    {"description": "Highlight the applied force", "actions": [
      {"op": "animate", "target": "pull", "anim": "indicate"},
      {"op": "wait", "seconds": 1}
    ]}
  ]
}""",
        "bad": """\
{
  "title": "Pulling a crate",
  "layout": {"regions": [{"name": "crate_area", "area": "left", "at": [-2.5, -0.5]}]},
  "beats": [
    {"description": "Identify the crate", "actions": [
      {"op": "set_title", "text": "Pulling a crate"},
      {"op": "add_shape", "id": "crate", "shape": "rect", "width": 2.6, "height": 1.6, "fill": "blue", "region": "crate_area"},
      {"op": "add_text", "id": "crate_name", "at": [-2.5, 0], "text": "Crate"}
    ]},
    {"description": "Place a rightward arrow", "actions": [
      {"op": "add_shape", "id": "pull", "shape": "arrow", "at": [0.5, -0.5], "direction": "right", "color": "yellow"}
    ]},
    {"description": "Add the caption", "actions": [
      {"op": "add_text", "id": "pull_name", "at": [0.5, 0.2], "text": "Applied force", "color": "yellow"}
    ]},
    {"description": "Hold the diagram", "actions": [{"op": "wait", "seconds": 1}]}
  ]
}""",
        "reason": "The fixed coordinates leave labels and the force arrow detached from their objects.",
    },
)

_V1_RULES = SPEC_CODER_SYSTEM_PROMPT.partition("FEW-SHOT EXAMPLE")[0].strip()
SPEC_CODER_V2_SYSTEM_PROMPT = "\n\n".join((
    _V2_VOCABULARY.strip(),
    _V1_RULES,
    "FEW-SHOT EXAMPLES",
    *(
        f'{example["name"]}\n\nGOOD\n{example["good"]}\n\n'
        f'BAD\n{example["bad"]}\n{example["reason"]}'
        for example in SPEC_CODER_V2_EXAMPLES
    ),
))
