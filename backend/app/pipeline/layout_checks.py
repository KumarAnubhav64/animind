"""Deterministic layout checks over a geometry probe (pure functions, no I/O).

Thresholds come from the Phase 3 design (sections 5.3 and 5.8): safe content
area, 0.2 clearance, min font 20, min contrast 2.5:1, overlap rho bands.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.pipeline.geometry_probe import ObjBox, ProbeResult, Snapshot
from app.pipeline.kits.base import KitOutline
from app.pipeline.kits.registry import kit_outline
from app.schemas.spec import SceneSpec, SpecActionV2

SAFE_X0, SAFE_X1 = -6.75, 6.75
SAFE_Y0, SAFE_Y1 = -2.5, 2.2
CLEARANCE = 0.2
MIN_FONT_SIZE = 20.0
MIN_CONTRAST = 2.5
OVERLAP_WARN = 0.15
OVERLAP_BLOCK = 0.5
EMPTY_FRAME_MIN_COVER = 0.25
DEFAULT_BG = "#1c1c1c"
FRAME_HALF_W, FRAME_HALF_H = 7.1, 4.0
TEXT_KINDS = {"text", "equation", "label", "title"}
_EPS = 1e-9


class Relations(BaseModel):
    label_target: dict[str, str] = Field(default_factory=dict)
    connector_ends: dict[str, tuple[str, str]] = Field(default_factory=dict)
    group_children: dict[str, list[str]] = Field(default_factory=dict)
    container_of: dict[str, str] = Field(default_factory=dict)  # container box id -> group id
    beat_adds: dict[int, list[str]] = Field(default_factory=dict)
    beat_removes: dict[int, list[str]] = Field(default_factory=dict)
    decor: set[str] = Field(default_factory=set)
    kit_ids: set[str] = Field(default_factory=set)
    overlap_pairs: list[tuple[str, str]] = Field(default_factory=list)
    coordinate_vectors: dict[str, tuple[str, int, int]] = Field(default_factory=dict)


class Defect(BaseModel):
    check: Literal[
        "overlap", "out_of_frame", "clearance", "text_size", "contrast",
        "empty_frame", "coverage", "unlabelled_object", "vector_geometry", "camera_framing",
    ]
    severity: Literal["blocking", "warning"]
    object_ids: list[str]
    beat: int | None = None
    detail: str
    suggestion: dict | None = None


def relations_from_spec(spec: SceneSpec) -> Relations:
    """Extract relations from a v1 or v2 spec. Beat indices are 0-based, matching
    the probe's ``spec_beat``. Curves are recorded in ``label_target`` against
    their axes so a curve drawn on its axes is exempt from overlap."""
    rel = Relations()
    kits: dict[str, tuple[KitOutline, set[str]]] = {}
    for bi, beat in enumerate(spec.beats):
        adds: list[str] = []
        removes: list[str] = []
        for action in beat.actions:
            op = action.op
            aid = action.id
            if aid and getattr(action, "role", None) == "decor":
                rel.decor.add(aid)
            if isinstance(action, SpecActionV2) and op in {"use_kit", "reveal"}:
                kit_id = aid if op == "use_kit" else action.target
                if op == "use_kit" and kit_id and (outline := kit_outline(action)):
                    kits[kit_id] = (outline, set())
                    rel.kit_ids.add(kit_id)
                    rel.label_target.update(outline.label_target)
                    rel.connector_ends.update(outline.connector_ends)
                    rel.overlap_pairs.extend(outline.overlap_pairs)
                    rel.coordinate_vectors.update(outline.coordinate_vectors)
                    rel.group_children[kit_id] = [child.id for child in outline.children]
                    rel.decor.update(child.id for child in outline.children if child.kind == "decor")
                if kit_id in kits:
                    outline, shown = kits[kit_id]
                    for item in outline.select_items(action.items):
                        if item not in shown:
                            if not shown:
                                adds.append(kit_id)
                            adds.extend(outline.item_children[item])
                            shown.add(item)
            if op.startswith("add_") and aid:
                adds.append(aid)
            if op == "label" and aid:
                adds.append(aid)
                if action.target:
                    rel.label_target[aid] = action.target
            if op == "connect" and aid:
                adds.append(aid)
                if action.from_id and action.to:
                    rel.connector_ends[aid] = (action.from_id, action.to)
            if op == "add_curve" and aid and action.target:
                rel.label_target[aid] = action.target
            if op == "add_group" and aid:
                children = getattr(action, "children", None)
                if children:
                    rel.group_children[aid] = list(children)
                if getattr(action, "container", None):
                    rel.container_of[f"{aid}__box"] = aid
            if op == "remove":
                ref = action.target or action.id
                if ref == "all":
                    removes.extend(adds)
                    kits.clear()
                elif ref:
                    removes.append(ref)
                    if ref in kits:
                        removes.extend(rel.group_children[ref])
                        del kits[ref]
            if op == "clear":
                removes.extend(adds)
                kits.clear()
        if adds:
            rel.beat_adds[bi] = adds
        if removes:
            rel.beat_removes[bi] = removes
    return rel


def top_level_ids(spec: SceneSpec) -> set[str]:
    relations = relations_from_spec(spec)
    kit_children = {child for kit_id in relations.kit_ids
                    for child in relations.group_children[kit_id]}
    added = {object_id for ids in relations.beat_adds.values() for object_id in ids}
    return (added - kit_children) | relations.kit_ids


# ---------------------------------------------------------------- geometry

def _area(o: ObjBox) -> float:
    return max(0.0, o.x1 - o.x0) * max(0.0, o.y1 - o.y0)


def _intersection_area(a: ObjBox, b: ObjBox) -> float:
    w = min(a.x1, b.x1) - max(a.x0, b.x0)
    h = min(a.y1, b.y1) - max(a.y0, b.y0)
    return w * h if w > 0 and h > 0 else 0.0


def _rho(a: ObjBox, b: ObjBox) -> float:
    m = min(_area(a), _area(b))
    if m < _EPS:
        return 0.0
    return _intersection_area(a, b) / m


def _gap(a: ObjBox, b: ObjBox) -> float:
    dx = max(0.0, a.x0 - b.x1, b.x0 - a.x1)
    dy = max(0.0, a.y0 - b.y1, b.y0 - a.y1)
    return math.hypot(dx, dy)


def _r(x: float) -> float:
    return round(x + 0.0, 3)


# --------------------------------------------------------------- contrast

def _luminance(hexc: str) -> float:
    h = hexc.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    chans = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        chans.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * chans[0] + 0.7152 * chans[1] + 0.0722 * chans[2]


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """WCAG contrast ratio between two hex colours."""
    l1, l2 = _luminance(fg_hex), _luminance(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


# ---------------------------------------------------------------- relations

def _exempt_pairs(rel: Relations) -> set[frozenset[str]]:
    pairs = {frozenset(pair) for pair in rel.overlap_pairs}
    for lab, tgt in rel.label_target.items():
        pairs.add(frozenset((lab, tgt)))
    for con, (a, b) in rel.connector_ends.items():
        pairs.add(frozenset((con, a)))
        pairs.add(frozenset((con, b)))
    for grp, kids in rel.group_children.items():
        for k in kids:
            pairs.add(frozenset((grp, k)))
    for box, grp in rel.container_of.items():
        pairs.add(frozenset((box, grp)))
        for k in rel.group_children.get(grp, []):
            pairs.add(frozenset((box, k)))
    return pairs


def _related(a: ObjBox, b: ObjBox, pairs: set[frozenset[str]]) -> bool:
    if a.id == b.id:
        return True
    if frozenset((a.id, b.id)) in pairs:
        return True
    return a.parent == b.id or b.parent == a.id


# ----------------------------------------------------------------- suggest

def _clamp_center(box: ObjBox, cx: float, cy: float) -> list[float]:
    hw, hh = (box.x1 - box.x0) / 2, (box.y1 - box.y0) / 2
    lo_x, hi_x = SAFE_X0 + hw, SAFE_X1 - hw
    lo_y, hi_y = SAFE_Y0 + hh, SAFE_Y1 - hh
    cx = (SAFE_X0 + SAFE_X1) / 2 if lo_x > hi_x else min(max(cx, lo_x), hi_x)
    cy = (SAFE_Y0 + SAFE_Y1) / 2 if lo_y > hi_y else min(max(cy, lo_y), hi_y)
    return [_r(cx), _r(cy)]


def _overlap_suggestion(a: ObjBox, b: ObjBox) -> dict:
    small, big = (a, b) if (_area(a), a.id) <= (_area(b), b.id) else (b, a)
    cx, cy = (small.x0 + small.x1) / 2, (small.y0 + small.y1) / 2
    w, h = small.x1 - small.x0, small.y1 - small.y0
    cands = [  # (displacement, new centre)
        (small.x1 - (big.x0 - CLEARANCE), (big.x0 - CLEARANCE - w / 2, cy)),
        ((big.x1 + CLEARANCE) - small.x0, (big.x1 + CLEARANCE + w / 2, cy)),
        (small.y1 - (big.y0 - CLEARANCE), (cx, big.y0 - CLEARANCE - h / 2)),
        ((big.y1 + CLEARANCE) - small.y0, (cx, big.y1 + CLEARANCE + h / 2)),
    ]
    inside = [
        c for c in cands
        if SAFE_X0 <= c[1][0] - w / 2 and c[1][0] + w / 2 <= SAFE_X1
        and SAFE_Y0 <= c[1][1] - h / 2 and c[1][1] + h / 2 <= SAFE_Y1
    ]
    _, (nx, ny) = min(inside or cands, key=lambda c: c[0])
    return {"id": small.id, "at": _clamp_center(small, nx, ny)}


def _frame_suggestion(o: ObjBox) -> dict:
    w, h = o.x1 - o.x0, o.y1 - o.y0
    if w > SAFE_X1 - SAFE_X0 or h > SAFE_Y1 - SAFE_Y0:
        s = min((SAFE_X1 - SAFE_X0) / max(w, _EPS), (SAFE_Y1 - SAFE_Y0) / max(h, _EPS)) * 0.95
        return {"id": o.id, "width": _r(w * s), "height": _r(h * s)}
    dx = dy = 0.0
    if o.x0 < SAFE_X0:
        dx = (SAFE_X0 - o.x0) + CLEARANCE
    elif o.x1 > SAFE_X1:
        dx = -((o.x1 - SAFE_X1) + CLEARANCE)
    if o.y0 < SAFE_Y0:
        dy = (SAFE_Y0 - o.y0) + CLEARANCE
    elif o.y1 > SAFE_Y1:
        dy = -((o.y1 - SAFE_Y1) + CLEARANCE)
    cx, cy = (o.x0 + o.x1) / 2 + dx, (o.y0 + o.y1) / 2 + dy
    return {"id": o.id, "at": _clamp_center(o, cx, cy)}


# ------------------------------------------------------------------ checks

def _per_snapshot(snap: Snapshot, rel: Relations, pairs: set[frozenset[str]]):
    """Yield (check, key_ids, severity, detail, suggestion, rank) for one snapshot."""
    vis = [o for o in snap.objects if o.visible and o.kind != "group"]

    for i, a in enumerate(vis):
        for b in vis[i + 1:]:
            if _related(a, b, pairs):
                continue
            rho = _rho(a, b)
            if rho > OVERLAP_WARN:
                sev = "blocking" if rho >= OVERLAP_BLOCK else "warning"
                yield ("overlap", sorted((a.id, b.id)), sev,
                       f"{a.id} and {b.id} overlap (rho={rho:.2f})",
                       _overlap_suggestion(a, b), rho)
                continue
            if a.kind in TEXT_KINDS or b.kind in TEXT_KINDS:
                g = _gap(a, b)
                if g < CLEARANCE:
                    yield ("clearance", sorted((a.id, b.id)), "warning",
                           f"{a.id} and {b.id} are {g:.2f} apart (< {CLEARANCE})",
                           None, -g)

    for o in vis:
        if o.kind != "title" and (
            o.x0 < SAFE_X0 - _EPS or o.x1 > SAFE_X1 + _EPS
            or o.y0 < SAFE_Y0 - _EPS or o.y1 > SAFE_Y1 + _EPS
        ):
            over = max(SAFE_X0 - o.x0, o.x1 - SAFE_X1, SAFE_Y0 - o.y0, o.y1 - SAFE_Y1)
            yield ("out_of_frame", [o.id], "blocking",
                   f"{o.id} extends {over:.2f} outside the safe area",
                   _frame_suggestion(o), over)
        if o.kind in TEXT_KINDS:
            if o.font_size is not None and o.font_size < MIN_FONT_SIZE:
                yield ("text_size", [o.id], "warning",
                       f"{o.id} font size {o.font_size:.0f} < {MIN_FONT_SIZE:.0f}",
                       None, -o.font_size)
            fg = o.fill or o.stroke
            if fg:
                bg = _background_for(o, vis)
                ratio = contrast_ratio(fg, bg)
                if ratio < MIN_CONTRAST:
                    yield ("contrast", [o.id], "warning",
                           f"{o.id} text {fg} on {bg} has contrast {ratio:.2f}:1 (< {MIN_CONTRAST}:1)",
                           None, -ratio)


def _background_for(text: ObjBox, objs: list[ObjBox]) -> str:
    cx, cy = (text.x0 + text.x1) / 2, (text.y0 + text.y1) / 2
    for o in reversed(objs):
        if o.id == text.id or o.kind in TEXT_KINDS or not o.fill or o.fill_opacity <= 0.5:
            continue
        if o.x0 <= cx <= o.x1 and o.y0 <= cy <= o.y1:
            return o.fill
    return DEFAULT_BG


def _is_present(o: ObjBox | None) -> bool:
    if o is None or not o.visible:
        return False
    if (o.x1 - o.x0) <= _EPS and (o.y1 - o.y0) <= _EPS:
        return False
    if o.kind != "group" and o.fill_opacity <= 0 and o.stroke_opacity <= 0:
        return False
    return not (o.x1 < -FRAME_HALF_W or o.x0 > FRAME_HALF_W
                or o.y1 < -FRAME_HALF_H or o.y0 > FRAME_HALF_H)


def _unlabelled(snapshot: Snapshot, relations: Relations):
    objects = [obj for obj in snapshot.objects if obj.visible]
    by_id = {obj.id: obj for obj in objects}
    texts = [obj for obj in objects if (obj.kind or obj.inferred_kind) in TEXT_KINDS]
    labelled = {relations.label_target[obj.id] for obj in texts if obj.id in relations.label_target}
    for obj in objects:
        if obj.id in labelled or obj.id in relations.decor:
            continue
        kind = obj.kind or obj.inferred_kind
        if kind not in {"shape", "kit_tile", "asset"}:
            continue
        if kind == "shape" and obj.fill_opacity <= 0:
            continue
        # Kit icons share the visible labelled tile. An unrendered label cannot
        # satisfy the check, even if a corresponding action exists in the spec.
        host = by_id.get(relations.label_target.get(obj.id))
        if kind == "asset" and host and host.kind == "kit_tile" and host.id in labelled:
            continue
        if not any(
            obj.x0 <= text.x0 <= text.x1 <= obj.x1 and obj.y0 <= text.y0 <= text.y1 <= obj.y1
            for text in texts if text.kind != "title"
        ):
            yield obj.id


def _vector_errors(snapshot: Snapshot, relations: Relations):
    objects = {obj.id: obj for obj in snapshot.objects if obj.visible}
    for arrow_id, (axes_id, x, y) in relations.coordinate_vectors.items():
        arrow = objects.get(arrow_id)
        if arrow is None:
            continue  # Coverage checks absent objects when they are first revealed.
        axes = objects.get(axes_id)
        ids = [arrow_id, axes_id]
        if arrow.arrow_endpoints is None or axes is None or axes.axes_basis is None:
            yield ids, "Coordinate vector requires a visible tipped arrow and measurable axes"
            continue
        origin, x_unit, y_unit = axes.axes_basis
        start, tip = arrow.arrow_endpoints
        target = tuple(o + x * (u - o) + y * (v - o) for o, u, v in zip(origin, x_unit, y_unit))
        if math.dist(start, origin) > 1e-4 or math.dist(tip, target) > 1e-4:
            yield ids, f"Arrow tail and tip must match (0, 0) and ({x}, {y}) on its axes"
        elif not math.isclose(math.dist(origin, x_unit), math.dist(origin, y_unit), abs_tol=1e-4):
            yield ids, "Coordinate vector requires equal unit lengths along x and y"


def check_layout(
    probe: ProbeResult, relations: Relations, check_unlabelled: bool = False,
) -> list[Defect]:
    pairs = _exempt_pairs(relations)
    best: dict[tuple, tuple[float, Defect]] = {}
    order: list[tuple] = []

    def record(check, ids, sev, detail, sugg, beat, rank):
        key = (check, tuple(sorted(ids)), beat)
        d = Defect(check=check, severity=sev, object_ids=list(ids), beat=beat,
                   detail=detail, suggestion=sugg)
        if key not in best:
            order.append(key)
            best[key] = (rank, d)
        elif rank > best[key][0]:
            best[key] = (rank, d)

    last_by_beat: dict[int, Snapshot] = {}
    for snap in probe.snapshots:
        last_by_beat[snap.beat] = snap
        for check, ids, sev, detail, sugg, rank in _per_snapshot(snap, relations, pairs):
            record(check, ids, sev, detail, sugg, snap.beat, rank)

    for beat, snap in last_by_beat.items():
        if relations.coordinate_vectors:
            for ids, detail in _vector_errors(snap, relations):
                record("vector_geometry", ids, "blocking", detail, None, beat, 0.0)
        if check_unlabelled:
            for oid in _unlabelled(snap, relations):
                record("unlabelled_object", [oid], "blocking", f"{oid} has no visible label",
                       None, beat, 0.0)
        adds = relations.beat_adds.get(beat, [])
        removed = set(relations.beat_removes.get(beat, []))
        by_id = {o.id: o for o in snap.objects}

        if snap.camera_frame:
            left, bottom, right, top = snap.camera_frame
            if right - left < 13.5:  # zoomed in: no label may be left half-visible
                for obj in snap.objects:
                    if obj.kind not in {"equation", "text"} or not obj.visible or obj.id in adds:
                        continue
                    overlaps = obj.x1 > left and obj.x0 < right and obj.y1 > bottom and obj.y0 < top
                    inside = obj.x0 >= left and obj.y0 >= bottom and obj.x1 <= right and obj.y1 <= top
                    if overlaps and not inside:
                        record("camera_framing", [obj.id], "blocking",
                               f"{obj.id} is half cut off by the zoomed camera in beat {beat}",
                               None, beat, 0.0)
            for oid in adds:
                obj = by_id.get(oid)
                if obj is None or obj.kind not in {"equation", "text"} or not obj.visible:
                    continue
                if obj.x0 < left or obj.y0 < bottom or obj.x1 > right or obj.y1 > top:
                    record("camera_framing", [oid], "blocking",
                           f"{oid} is cropped by the camera at the end of beat {beat}",
                           None, beat, 0.0)

        if probe.tagged:
            for oid in adds:
                if oid in removed or oid in relations.kit_ids:
                    continue
                if not _is_present(by_id.get(oid)):
                    record("coverage", [oid], "blocking",
                           f"{oid} is added in beat {beat} but is missing or invisible at its end",
                           None, beat, 0.0)

        if len(adds) >= 2:
            content = [o for o in snap.objects if o.visible and o.kind != "title"]
            covered = 0.0
            if content:
                x0 = max(min(o.x0 for o in content), SAFE_X0)
                x1 = min(max(o.x1 for o in content), SAFE_X1)
                y0 = max(min(o.y0 for o in content), SAFE_Y0)
                y1 = min(max(o.y1 for o in content), SAFE_Y1)
                if x1 > x0 and y1 > y0:
                    covered = (x1 - x0) * (y1 - y0) / ((SAFE_X1 - SAFE_X0) * (SAFE_Y1 - SAFE_Y0))
            if covered < EMPTY_FRAME_MIN_COVER:
                record("empty_frame", [], "warning",
                       f"content covers {covered:.0%} of the safe area at the end of beat {beat}",
                       None, beat, 0.0)

    return [best[k][1] for k in order]


def layout_score(defects: list[Defect]) -> int:
    blocking = sum(1 for d in defects if d.severity == "blocking")
    return blocking * 10 + (len(defects) - blocking)


def occupancy_grid(snapshot: Snapshot) -> list[float]:
    """Fraction covered in each of four columns by three rows, top to bottom."""
    width = (SAFE_X1 - SAFE_X0) / 4
    height = (SAFE_Y1 - SAFE_Y0) / 3
    objects = [obj for obj in snapshot.objects if obj.visible and obj.kind not in {"title", "group"}]
    coverage = []
    for row in range(3):
        top = SAFE_Y1 - row * height
        for column in range(4):
            left = SAFE_X0 + column * width
            clipped = [
                (max(left, obj.x0), min(left + width, obj.x1),
                 max(top - height, obj.y0), min(top, obj.y1))
                for obj in objects
            ]
            coverage.append(round(_union_area(clipped) / (width * height), 3))
    return coverage


def _union_area(rectangles: list[tuple[float, float, float, float]]) -> float:
    rects = [rect for rect in rectangles if rect[0] < rect[1] and rect[2] < rect[3]]
    edges = sorted({x for x0, x1, _, _ in rects for x in (x0, x1)})
    area = 0.0
    for start, end in zip(edges, edges[1:]):
        intervals = sorted((y0, y1) for x0, x1, y0, y1 in rects if x0 <= start and x1 >= end)
        height = 0.0
        previous_end = -math.inf
        for y0, y1 in intervals:
            height += max(0.0, y1 - max(y0, previous_end))
            previous_end = max(previous_end, y1)
        area += (end - start) * height
    return area
