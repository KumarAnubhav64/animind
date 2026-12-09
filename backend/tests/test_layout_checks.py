"""Tests for pure layout checks."""

from __future__ import annotations

from app.pipeline.geometry_probe import ObjBox, ProbeResult, Snapshot

from app.pipeline.layout_checks import (
    Defect,
    Relations,
    check_layout,
    contrast_ratio,
    layout_score,
    relations_from_spec,
)
from app.schemas.spec import SceneSpec


def box(id, x0, y0, x1, y1, kind="shape", **kw):
    kw.setdefault("fill_opacity", 1.0)
    kw.setdefault("stroke_opacity", 1.0)
    return ObjBox(id=id, kind=kind, x0=x0, y0=y0, x1=x1, y1=y1, **kw)


def probe(*objs, beat=0, tagged=True):
    return ProbeResult(snapshots=[Snapshot(beat=beat, t=1.0, objects=list(objs))], tagged=tagged)


def checks(defects, name):
    return [d for d in defects if d.check == name]


def test_overlap_blocking_and_warning_bands():
    # b fully inside a -> rho 1.0 blocking
    d = check_layout(probe(box("a", -2, -1, 2, 1), box("b", -1, -0.5, 1, 0.5)), Relations())
    ov = checks(d, "overlap")
    assert len(ov) == 1 and ov[0].severity == "blocking"
    assert ov[0].suggestion["id"] == "b"
    # rho = 0.3 -> warning
    d = check_layout(probe(box("a", -3, -1, 1, 1), box("c", 0.7, -1, 1.7, 1)), Relations())
    ov = checks(d, "overlap")
    assert len(ov) == 1 and ov[0].severity == "warning"
    # rho 0.1 -> nothing
    d = check_layout(probe(box("a", -3, -1, 1, 1), box("c", 0.9, -1, 1.9, 1)), Relations())
    assert not checks(d, "overlap")


def test_overlap_suggestion_moves_smaller_inside_safe_area():
    d = check_layout(probe(box("big", -2, -1, 2, 1), box("small", 1, -0.5, 3, 0.5)), Relations())
    s = checks(d, "overlap")[0].suggestion
    assert s["id"] == "small"
    x, y = s["at"]
    assert x - 1 >= 2.2 - 1e-6 or x + 1 <= -2.2 + 1e-6 or abs(y) >= 1.2 + 0.5 - 1e-6
    assert -6.75 <= x - 1 and x + 1 <= 6.75 and -2.5 <= y - 0.5 and y + 0.5 <= 2.2


def test_label_inside_target_not_flagged():
    rel = Relations(label_target={"lbl": "box1"})
    d = check_layout(probe(box("box1", -2, -1, 2, 1), box("lbl", -0.5, -0.2, 0.5, 0.2, kind="label",
                                                           font_size=28, fill="#ffffff")), rel)
    assert not checks(d, "overlap") and not checks(d, "clearance")


def test_connector_touching_endpoints_not_flagged():
    rel = Relations(connector_ends={"arr": ("a", "b")})
    d = check_layout(probe(
        box("a", -4, -0.5, -2, 0.5), box("b", 2, -0.5, 4, 0.5),
        box("arr", -2.1, -0.05, 2.1, 0.05, kind="connector")), rel)
    assert not checks(d, "overlap") and not checks(d, "clearance")


def test_group_member_vs_container_not_flagged():
    rel = Relations(group_children={"g": ["m1"]}, container_of={"g__box": "g"})
    d = check_layout(probe(box("g__box", -3, -1.5, 3, 1.5, kind="container"),
                           box("m1", -1, -0.5, 1, 0.5)), rel)
    assert not checks(d, "overlap")
    d = check_layout(probe(box("g__box", -3, -1.5, 3, 1.5, kind="container"),
                           box("g", -2.9, -1.4, 2.9, 1.4, kind="group")), rel)
    assert not checks(d, "overlap")
    # without the relation it is flagged
    d = check_layout(probe(box("g__box", -3, -1.5, 3, 1.5, kind="container"),
                           box("m1", -1, -0.5, 1, 0.5)), Relations())
    assert checks(d, "overlap")


def test_overlap_with_title_flagged():
    d = check_layout(probe(box("title", -3, 1.9, 3, 2.6, kind="title", fill="#ffffff", font_size=40),
                           box("note", -1, 1.5, 1, 2.1, kind="text", fill="#ffffff", font_size=24)),
                     Relations())
    assert any(set(x.object_ids) == {"title", "note"} for x in checks(d, "overlap"))
    assert not checks(d, "out_of_frame")  # the title lives above the safe band


def test_out_of_frame_flagged_with_suggestion():
    d = check_layout(probe(box("r", 5.5, -0.5, 7.5, 0.5)), Relations())
    of = checks(d, "out_of_frame")
    assert len(of) == 1 and of[0].severity == "blocking"
    s = of[0].suggestion
    assert s["id"] == "r"
    x, y = s["at"]
    assert x + 1 <= 6.75 and abs(y) < 1e-6
    # inside passes
    assert not checks(check_layout(probe(box("r", 4, -0.5, 6, 0.5)), Relations()), "out_of_frame")


def test_clearance_warning_for_text():
    t = dict(kind="text", fill="#ffffff", font_size=24)
    d = check_layout(probe(box("t", -1, 0, 1, 0.5, **t), box("s", -1, -0.6, 1, -0.1)), Relations())
    cl = checks(d, "clearance")
    assert len(cl) == 1 and cl[0].severity == "warning"
    d = check_layout(probe(box("t", -1, 0, 1, 0.5, **t), box("s", -1, -1.0, 1, -0.5)), Relations())
    assert not checks(d, "clearance")


def test_text_size_warning():
    d = check_layout(probe(box("t", -1, 0, 1, 0.5, kind="text", fill="#ffffff", font_size=16)), Relations())
    assert len(checks(d, "text_size")) == 1
    d = check_layout(probe(box("t", -1, 0, 1, 0.5, kind="text", fill="#ffffff", font_size=20)), Relations())
    assert not checks(d, "text_size")


def test_contrast_warning_dark_text_on_teal():
    teal = box("bg", -2, -1, 2, 1, fill="#1abc9c", fill_opacity=1.0)
    txt = dict(kind="text", font_size=28)
    d = check_layout(probe(teal, box("t", -1, -0.2, 1, 0.2, fill="#16a085", **txt)), Relations())
    assert len(checks(d, "contrast")) == 1
    d = check_layout(probe(teal, box("t", -1, -0.2, 1, 0.2, fill="#000000", **txt)), Relations())
    assert not checks(d, "contrast")
    # default dark background: white text fine, dark text flagged
    d = check_layout(probe(box("t", -1, -0.2, 1, 0.2, fill="#ffffff", **txt)), Relations())
    assert not checks(d, "contrast")
    assert abs(contrast_ratio("#ffffff", "#000000") - 21.0) < 1e-6


def test_empty_frame_warning():
    rel = Relations(beat_adds={0: ["a", "b"]})
    d = check_layout(probe(box("a", -0.5, -0.5, 0, 0), box("b", 0.2, -0.5, 0.7, 0), box("title", -3, 2.3, 3, 2.8, kind="title",
                                                                                           fill="#ffffff", font_size=40)), rel)
    assert len(checks(d, "empty_frame")) == 1
    d = check_layout(probe(box("a", -6, -2, -0.5, 2), box("b", 0.5, -2, 6, 2)), rel)
    assert not checks(d, "empty_frame")
    # single add: not checked
    d = check_layout(probe(box("a", -0.5, -0.5, 0, 0)), Relations(beat_adds={0: ["a"]}))
    assert not checks(d, "empty_frame")


def test_coverage_blocking_for_invisible_added_object():
    rel = Relations(beat_adds={0: ["a", "b", "c"]}, beat_removes={0: ["c"]})
    d = check_layout(probe(box("a", -6, -2, -1, 2), box("b", 1, -2, 6, 2, visible=False)), rel)
    cov = checks(d, "coverage")
    assert [x.object_ids for x in cov] == [["b"]]  # a present, c removed in same beat
    assert cov[0].severity == "blocking"


def test_dedupe_across_rest_states():
    objs = [box("a", -2, -1, 2, 1), box("b", -1, -0.5, 1, 0.5)]
    p = ProbeResult(snapshots=[Snapshot(beat=0, t=1, objects=objs), Snapshot(beat=0, t=2, objects=objs),
                               Snapshot(beat=1, t=3, objects=objs)], tagged=True)
    d = check_layout(p, Relations())
    assert [x.beat for x in checks(d, "overlap")] == [0, 1]


def test_layout_score():
    mk = lambda sev: Defect(check="overlap", severity=sev, object_ids=["a"], beat=0, detail="")
    assert layout_score([mk("blocking"), mk("blocking"), mk("warning")]) == 21
    assert layout_score([]) == 0


def test_relations_from_v1_and_v2_specs():
    spec = SceneSpec.model_validate({
        "title": "t",
        "beats": [
            {"description": "b0", "actions": [
                {"op": "add_shape", "id": "a", "shape": "circle"},
                {"op": "add_shape", "id": "b", "shape": "square"},
                {"op": "connect", "id": "arr", "from": "a", "to": "b"},
                {"op": "label", "id": "lab", "target": "a", "text": "x"},
            ]},
            {"description": "b1", "actions": [{"op": "remove", "target": "a"}]},
        ]})
    r = relations_from_spec(spec)
    assert r.beat_adds[0] == ["a", "b", "arr", "lab"]
    assert r.beat_removes[1] == ["a"]
    assert r.connector_ends["arr"] == ("a", "b")
    assert r.label_target["lab"] == "a"

    class FakeAction:  # v2 shape: children/container read via getattr
        op, id, target, to, from_id = "add_group", "g", None, None, None
        children, container = ["a", "b"], "g__box"

    class FakeBeat:
        actions = [FakeAction()]

    class FakeSpec:
        beats = [FakeBeat()]

    r2 = relations_from_spec(FakeSpec())
    assert r2.group_children == {"g": ["a", "b"]} and r2.container_of == {"g__box": "g"}
