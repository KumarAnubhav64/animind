"""SceneSpec: declarative scene format. The LLM describes beats; our compiler
emits the Manim code. This eliminates API hallucinations and layout bugs by
construction."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.json_schema import SkipJsonSchema

# Area keys the compiler resolves natively; a custom region name containing
# one of these as a substring still lands in that area's anchor box.
_AREA_KEYWORDS = (
    "top_left", "top_right", "bottom_left", "bottom_right",
    "top", "bottom", "left", "right", "center",
)

_V1_OPS = (
    "set_title", "add_text", "add_equation", "add_shape", "add_asset",
    "add_axes", "add_bars", "add_curve", "label", "connect", "animate",
    "transform", "move", "rotate", "pulse", "remove", "clear", "wait",
)


class LayoutRegion(BaseModel):
    """A named spatial region in the scene with explicit coordinates."""
    model_config = ConfigDict(extra="ignore")

    name: str  # e.g. "circle_area", "sine_plot", "caption"
    area: str  # left|right|center|top|bottom|full
    description: str = ""  # what goes here
    at: list[float] | None = None  # explicit [x, y] center of region


class SceneLayout(BaseModel):
    """Spatial blueprint for the scene. The spec coder MUST define this before
    writing actions — it forces the LLM to think about WHERE things go before
    WHAT they are."""
    model_config = ConfigDict(extra="ignore")

    regions: list[LayoutRegion] = Field(
        description="Named spatial regions; actions will reference these by name"
    )
    notes: str = ""  # optional layout constraints or shared scale notes


class SpecAction(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    op: str  # validated leniently; the compiler ignores unknown ops
    id: str | None = None
    text: str | None = None
    tex: str | None = None
    shape: str | None = None  # circle|square|dot|triangle|diamond|ring|arrow|sphere|cube|cylinder|cone|torus
    asset: str | None = None  # pre-made asset: apple|car|building|earth|star|lightning|heart|checkmark|cross|person|gear|book
    color: str | None = None  # blue|red|green|yellow|teal|purple|orange|gold|white|grey|pink
    region: str | None = None  # center|left|right|top|bottom|top_left|top_right|bottom_left|bottom_right
    at: list[float] | None = None  # [x, y] in frame coords (-7..7, -4..4)
    scale: float | None = None
    target: str | None = None
    to: str | None = None  # connect endpoint
    anim: str | None = None
    seconds: float | None = None
    turns: float | None = None  # full rotations for rotate op (1.0 = one full turn)
    x_range: list[float] | None = None
    y_range: list[float] | None = None
    expr: str | None = None  # python lambda body in variable x, e.g. "x**2"
    offset: float | None = None  # vertical shift of a curve in plot data units
    direction: str | None = None  # up|down|left|right
    values: list[float] | None = None
    from_id: str | None = Field(default=None, alias="from")


class SpecBeat(BaseModel):
    description: str = Field(description="What is being said/shown in this beat")
    narration_cue: int | None = Field(
        default=None, description="Number of the narration cue this beat illustrates, when cues are supplied",
    )
    actions: list[SpecAction]


class SceneSpec(BaseModel):
    beat_ends: SkipJsonSchema[list[float] | None] = None
    title: str
    layout: SceneLayout | None = None  # spatial blueprint (recommended)
    beats: list[SpecBeat] = Field(
        description="4-8 beats; each beat is one narration thought with its visual actions"
    )

    @classmethod
    def _known_ops(cls) -> set[str]:
        return set(_V1_OPS)

    @staticmethod
    def _extra_defined_ids(action: SpecAction) -> set[str]:
        """Ids an action defines beyond `add_*` and `transform` (none in v1)."""
        return set()

    def validate_ids(self) -> list[str]:
        """Check that every object has an id and every reference points to a
        known id.  Returns a list of human-readable issue strings (empty =
        valid)."""
        issues: list[str] = []
        defined: set[str] = set()
        known_ops = self._known_ops()
        for bi, beat in enumerate(self.beats):
            for ai, action in enumerate(beat.actions):
                op = action.op
                if op not in known_ops:
                    issues.append(
                        f"beat {bi + 1} action {ai + 1}: unknown op '{op}' — "
                        f"must be one of {', '.join(sorted(known_ops))}"
                    )
                # add_* ops MUST have an id
                if op.startswith("add_") and action.id:
                    defined.add(action.id)
                elif op.startswith("add_") and not action.id:
                    issues.append(
                        f"beat {bi + 1} action {ai + 1}: {op} is missing an 'id' — "
                        "every object must have an id so it can be referenced later"
                    )
                # connect needs both endpoints
                if op == "connect":
                    fid = action.from_id
                    tid = action.to
                    if not fid:
                        issues.append(
                            f"beat {bi + 1} action {ai + 1}: connect is missing 'from' "
                            "(the source object id)"
                        )
                    elif fid not in defined:
                        issues.append(
                            f"beat {bi + 1} action {ai + 1}: connect 'from' = "
                            f"'{fid}' but no object with that id has been defined yet"
                        )
                    if not tid:
                        issues.append(
                            f"beat {bi + 1} action {ai + 1}: connect is missing 'to' "
                            "(the target object id)"
                        )
                    elif tid not in defined:
                        issues.append(
                            f"beat {bi + 1} action {ai + 1}: connect 'to' = "
                            f"'{tid}' but no object with that id has been defined yet"
                        )
                # add_curve plots a function onto an existing axes
                if op == "add_curve":
                    if not action.expr:
                        issues.append(
                            f"beat {bi + 1} action {ai + 1}: add_curve is missing 'expr' "
                            "(the function to plot in variable x, e.g. \"sin(x)\")"
                        )
                    if not action.target:
                        issues.append(
                            f"beat {bi + 1} action {ai + 1}: add_curve is missing 'target' "
                            "(the id of the axes to plot on)"
                        )
                    elif action.target not in defined:
                        issues.append(
                            f"beat {bi + 1} action {ai + 1}: add_curve 'target' = "
                            f"'{action.target}' but no object with that id has been defined yet"
                        )
                # animate/rotate/move/transform/remove need a target or id
                if op in ("animate", "rotate", "move", "transform", "remove"):
                    ref = action.target or action.id
                    if not ref:
                        issues.append(
                            f"beat {bi + 1} action {ai + 1}: {op} has no 'target' "
                            "— must reference an existing object id"
                        )
                    elif ref not in defined and ref != "all":
                        issues.append(
                            f"beat {bi + 1} action {ai + 1}: {op} target = "
                            f"'{ref}' but no object with that id has been defined yet"
                        )
                # track ids defined by transform (it changes an existing object)
                if op == "transform" and action.id:
                    defined.add(action.id)
                defined.update(self._extra_defined_ids(action))
        # Region references must resolve: either a layout-defined name, a bare
        # area key, or a custom name carrying an area keyword (the compiler
        # keyword-matches those). Anything else silently lands in center.
        if self.layout and self.layout.regions:
            named = {r.name.strip().lower() for r in self.layout.regions if r.name}
            for bi, beat in enumerate(self.beats):
                for ai, action in enumerate(beat.actions):
                    ref = (action.region or "").strip().lower()
                    if not ref or ref in named or ref in _AREA_KEYWORDS or (action.op == "use_kit" and ref == "full"):
                        continue
                    if any(k in ref for k in _AREA_KEYWORDS):
                        continue
                    issues.append(
                        f"beat {bi + 1} action {ai + 1}: region '{action.region}' is not "
                        f"defined in layout.regions — add a region with that name (with an "
                        f"area and at:[x,y]) or use a known area (left/right/center/top/bottom)"
                    )
        return issues

    def dump_clean_json(self, indent: int | None = None) -> str:
        """Dump spec as JSON with null fields stripped for readability."""
        import json

        def _strip_nulls(obj):
            if isinstance(obj, dict):
                return {k: _strip_nulls(v) for k, v in obj.items() if v is not None}
            if isinstance(obj, list):
                return [_strip_nulls(item) for item in obj]
            return obj

        raw = self.model_dump()
        cleaned = _strip_nulls(raw)
        return json.dumps(cleaned, indent=indent)


# ---------------------------------------------------------------- spec v2
# Additive vocabulary for the Quality v2 pipeline (design 5.2 / 5.8). The v1
# models above are untouched so the baseline `spec_coder` never sees these
# fields; `compile_spec(spec, mode="v2")` is the only consumer.

_V2_OPS = _V1_OPS + ("add_group", "use_kit", "reveal", "focus")
V1_SHAPES = (
    "circle", "square", "dot", "triangle", "diamond", "ring", "arrow",
    "sphere", "cube", "cylinder", "cone", "torus",
)
V2_POINT_SHAPES = {"line": 2, "polyline": 2, "polygon": 3}  # shape -> min points
V2_SHAPES = V1_SHAPES + ("rect",) + tuple(V2_POINT_SHAPES)
CONNECTOR_ANCHORS = ("top", "bottom", "left", "right", "center")
CONNECTOR_STYLES = ("arrow", "line", "double")
LABEL_RELATIONS = ("inside", "above", "below", "left", "right")


class SpecActionV2(SpecAction):
    kit: str | None = None
    slots: dict[str, Any] | None = None
    items: list[str] | None = None
    role: str | None = None
    width: float | None = None  # frame units (rect; optional size for other shapes/text/axes/bars)
    height: float | None = None
    fill: str | None = None  # palette color
    fill_opacity: float | None = None  # 0-1; default 0.85 when fill is set
    points: list[list[float]] | None = None  # [[x, y], ...] relative to the shape's `at`
    children: list[str] | None = None  # add_group members (defined earlier)
    container: bool | None = None  # add_group: draw a rounded box around the children
    from_anchor: str | None = None  # connect: top|bottom|left|right|center
    to_anchor: str | None = None
    style: str | None = None  # connect: arrow|line|double
    relation: str | None = None  # label: inside|above|below|left|right

    @field_validator("items", mode="before")
    @classmethod
    def _normalize_items(cls, value: Any) -> Any:
        return ["all"] if value == "all" else value


class SpecBeatV2(SpecBeat):
    actions: list[SpecActionV2]


class SceneSpecV2(SceneSpec):
    beats: list[SpecBeatV2] = Field(
        description="4-8 beats; each beat is one narration thought with its visual actions"
    )

    @classmethod
    def _known_ops(cls) -> set[str]:
        return set(_V2_OPS)

    @staticmethod
    def _extra_defined_ids(action: SpecAction) -> set[str]:
        # Labels and connectors are tagged objects in v2, so later actions
        # (animate, remove, add_group) may reference them.
        if action.op in ("label", "connect") and action.id:
            return {action.id}
        if action.op == "use_kit" and action.id:
            from app.pipeline.kits.registry import kit_outline

            outline = kit_outline(action)
            return {action.id, *(child.id for child in outline.children)} if outline else {action.id}
        return set()

    def validate_ids(self) -> list[str]:
        from app.pipeline.kits.registry import kit_outline, parse_slots

        issues = super().validate_ids()
        kits: dict[str, set[str]] = {}
        defined: set[str] = set()
        for bi, beat in enumerate(self.beats):
            for ai, a in enumerate(beat.actions):
                where = f"beat {bi + 1} action {ai + 1}"
                if a.op == "use_kit":
                    if not a.id or "." in a.id:
                        issues.append(f"{where}: use_kit needs an id without a dot")
                    parsed = parse_slots(a)
                    if isinstance(parsed, list):
                        issues.extend(f"{where}: {issue}" for issue in parsed)
                    outline = kit_outline(a)
                    if outline and a.id:
                        if self._extra_defined_ids(a) & defined:
                            issues.append(f"{where}: kit {a.id!r} reuses a defined id")
                        kits[a.id] = set(outline.items)
                if a.op in ("reveal", "use_kit"):
                    kit_id = a.target if a.op == "reveal" else a.id
                    if a.op == "reveal" and kit_id not in kits:
                        issues.append(f"{where}: reveal target {kit_id!r} must be a kit defined earlier")
                    elif kit_id in kits:
                        unknown = set(a.items or ()) - kits[kit_id] - {"all"}
                        if unknown:
                            issues.append(f"{where}: unknown kit items: {', '.join(sorted(unknown))}")
                if a.op == "label" and a.target and "." in a.target and a.target not in defined:
                    issues.append(f"{where}: label target {a.target!r} is not defined earlier")
                if a.op == "add_shape":
                    issues.extend(self._shape_issues(where, a))
                if a.op == "add_group":
                    if not a.children:
                        issues.append(
                            f"{where}: add_group needs 'children' — a list of ids of "
                            "objects defined earlier"
                        )
                    for child in a.children or []:
                        if child == a.id or child not in defined:
                            issues.append(
                                f"{where}: add_group child '{child}' is not an object "
                                "defined earlier in the scene"
                            )
                if a.op == "connect":
                    for name in ("from_anchor", "to_anchor"):
                        value = getattr(a, name)
                        if value is not None and value.strip().lower() not in CONNECTOR_ANCHORS:
                            issues.append(
                                f"{where}: connect {name} = '{value}' — must be one of "
                                f"{', '.join(CONNECTOR_ANCHORS)}"
                            )
                    if a.style is not None and a.style.strip().lower() not in CONNECTOR_STYLES:
                        issues.append(
                            f"{where}: connect style = '{a.style}' — must be one of "
                            f"{', '.join(CONNECTOR_STYLES)}"
                        )
                if a.op == "label" and a.relation is not None:
                    if a.relation.strip().lower() not in LABEL_RELATIONS:
                        issues.append(
                            f"{where}: label relation = '{a.relation}' — must be one of "
                            f"{', '.join(LABEL_RELATIONS)}"
                        )
                if a.fill_opacity is not None and not 0.0 <= a.fill_opacity <= 1.0:
                    issues.append(
                        f"{where}: fill_opacity = {a.fill_opacity:g} — must be between 0 and 1"
                    )
                if a.op.startswith("add_") and a.id:
                    defined.add(a.id)
                if a.op == "transform" and a.id:
                    defined.add(a.id)
                defined.update(self._extra_defined_ids(a))
        return issues

    @staticmethod
    def _shape_issues(where: str, a: SpecActionV2) -> list[str]:
        shape = (a.shape or "circle").strip().lower()
        if shape not in V2_SHAPES:
            return [f"{where}: shape '{a.shape}' is unknown — must be one of {', '.join(V2_SHAPES)}"]
        issues: list[str] = []
        if shape == "rect" and not (a.width and a.width > 0 and a.height and a.height > 0):
            issues.append(
                f"{where}: rect needs 'width' and 'height' (positive, in frame units)"
            )
        need = V2_POINT_SHAPES.get(shape)
        if need:
            points = a.points or []
            if len(points) < need:
                issues.append(
                    f"{where}: {shape} needs at least {need} points in 'points' "
                    "(each [x, y], relative to the shape's 'at')"
                )
            if any(len(p) != 2 for p in points):
                issues.append(f"{where}: every point of {shape} must be [x, y]")
        return issues
