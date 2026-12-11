"""Geometry probe: runs scene code through Manim's dry-run mode and records
the real bounding boxes of tagged mobjects at every rest state."""

import asyncio
import json
import textwrap

import pytest

from app.pipeline.geometry_probe import ProbeError, ProbeResult, probe_scene


pytestmark = pytest.mark.render


TAG_PRELUDE = textwrap.dedent(
    """
    from manim import *


    def _tag(m, spec_id, kind):
        m.spec_id = spec_id
        m.spec_kind = kind
        return m

    """
)


def _probe(code: str, tmp_path, timeout_s: float = 60) -> ProbeResult:
    return asyncio.run(probe_scene(code, tmp_path, timeout_s=timeout_s))


def _find(snapshot, obj_id):
    return next(o for o in snapshot.objects if o.id == obj_id)


def test_probe_measures_tagged_rect_bounds(tmp_path):
    code = TAG_PRELUDE + textwrap.dedent(
        """
        class VideoScene(Scene):
            def construct(self):
                self.spec_beat = 0
                box = _tag(Rectangle(width=4, height=2, color=BLUE,
                                     fill_color=RED, fill_opacity=0.5), "box", "rect")
                box.move_to([1, 0, 0])
                self.play(FadeIn(box))
        """
    )
    result = _probe(code, tmp_path)

    assert result.tagged is True
    assert result.snapshots, "expected at least one snapshot"
    box = _find(result.snapshots[-1], "box")
    assert box.kind == "rect"
    for got, want in zip((box.x0, box.y0, box.x1, box.y1), (-1.0, -1.0, 3.0, 1.0)):
        assert got == pytest.approx(want, abs=0.05)
    assert box.visible is True
    assert box.fill is not None and box.fill.startswith("#")
    assert box.fill_opacity == pytest.approx(0.5, abs=0.01)
    assert box.parent is None
    assert box.font_size is None
    assert (tmp_path / "probe.json").is_file()
    json.loads((tmp_path / "probe.json").read_text())


def test_probe_records_rest_state_per_play_and_beat(tmp_path):
    code = TAG_PRELUDE + textwrap.dedent(
        """
        class VideoScene(Scene):
            def construct(self):
                self.spec_beat = 0
                a = _tag(Circle(radius=0.5), "a", "circle")
                self.play(Create(a), run_time=0.5)
                self.spec_beat = 1
                b = _tag(Square(side_length=1).shift(RIGHT * 2), "b", "rect")
                self.play(Create(b), run_time=0.5)
                self.wait(0.5)
        """
    )
    result = _probe(code, tmp_path)

    assert len(result.snapshots) >= 2
    beats = {s.beat for s in result.snapshots}
    assert {0, 1} <= beats
    first = result.snapshots[0]
    assert first.beat == 0
    assert [o.id for o in first.objects] == ["a"]
    beat1 = [s for s in result.snapshots if s.beat == 1]
    assert {o.id for o in beat1[-1].objects} == {"a", "b"}
    times = [s.t for s in result.snapshots]
    assert times == sorted(times)
    assert times[-1] >= 1.0


def test_probe_untagged_scene_uses_indices(tmp_path):
    code = textwrap.dedent(
        """
        from manim import *


        class VideoScene(Scene):
            def construct(self):
                self.add(Square())
                self.play(FadeIn(Circle().shift(RIGHT * 3)))
        """
    )
    result = _probe(code, tmp_path)

    assert result.tagged is False
    last = result.snapshots[-1]
    assert [o.id for o in last.objects] == ["m0", "m1"]
    assert all(o.kind is None for o in last.objects)
    assert _find(last, "m1").x0 == pytest.approx(2.0, abs=0.05)


def test_probe_reports_construct_exception(tmp_path):
    code = textwrap.dedent(
        """
        from manim import *


        class VideoScene(Scene):
            def construct(self):
                self.add(Square())
                raise ValueError("boom from construct 42")
        """
    )
    with pytest.raises(ProbeError) as excinfo:
        _probe(code, tmp_path)
    assert "boom from construct 42" in str(excinfo.value)


def test_probe_text_font_size_recorded(tmp_path):
    code = TAG_PRELUDE + textwrap.dedent(
        """
        class VideoScene(Scene):
            def construct(self):
                self.spec_beat = 0
                title = _tag(Text("Buoyancy", font_size=40), "title", "text")
                title.to_edge(UP)
                self.add(title)
                self.wait(0.2)
        """
    )
    result = _probe(code, tmp_path)

    title = _find(result.snapshots[-1], "title")
    assert title.font_size == pytest.approx(40, abs=0.5)
    assert title.x1 > title.x0 and title.y1 > title.y0
    assert title.visible is True


def test_probe_group_members_have_parent_and_invisible_flag(tmp_path):
    code = TAG_PRELUDE + textwrap.dedent(
        """
        class VideoScene(Scene):
            def construct(self):
                self.spec_beat = 0
                hull = _tag(Rectangle(width=2, height=1), "hull", "rect")
                ghost = _tag(Square(side_length=1).set_opacity(0), "ghost", "rect")
                ghost.shift(LEFT * 3)
                boat = _tag(VGroup(hull, ghost), "boat", "group")
                self.add(boat)
                self.wait(0.1)
        """
    )
    result = _probe(code, tmp_path)

    last = result.snapshots[-1]
    ids = {o.id for o in last.objects}
    assert {"boat", "hull", "ghost"} <= ids
    assert _find(last, "boat").parent is None
    assert _find(last, "hull").parent == "boat"
    assert _find(last, "ghost").parent == "boat"
    assert _find(last, "ghost").visible is False
    assert _find(last, "hull").visible is True


def test_probe_times_out_and_raises(tmp_path):
    code = textwrap.dedent(
        """
        from manim import *
        import time


        class VideoScene(Scene):
            def construct(self):
                time.sleep(30)
        """
    )
    with pytest.raises(ProbeError) as excinfo:
        _probe(code, tmp_path, timeout_s=3)
    assert "timed out" in str(excinfo.value).lower()
