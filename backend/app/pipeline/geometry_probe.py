"""Dry-run geometry probe (Phase 3, design 5.3).

Runs compiled scene code through Manim's ``--dry_run`` mode (no frames are
written) with a probe footer that records, at every rest state, the real
bounding box, colours, opacity and font size of every mobject that carries a
spec id. Rest states are: the end of each outermost ``Scene.play`` /
``Scene.wait`` call, and once after ``construct`` returns.

Tag contract (written by the v2 spec compiler):
- ``_tag(m, spec_id, kind)`` sets ``m.spec_id`` and ``m.spec_kind``;
- the scene sets ``self.spec_beat = <int>`` at the start of each beat;
- the title is tagged ``title``.

Scenes with no tagged mobject at all (raw LLM code, v1 scenes) are probed
untagged: top-level ``self.mobjects`` are recorded as ``m<index>`` and the
result has ``tagged=False``.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

from pydantic import BaseModel

from app.pipeline.renderer import normalize_manim_code


PROBE_JSON = "probe.json"
PROBE_SCENE_FILE = "probe_scene.py"
_PROBE_MEDIA_DIR = ".probe-media"
_KILL_WAIT_S = 10
_OUTPUT_TAIL_CHARS = 4000
Point = tuple[float, float, float]


class ObjBox(BaseModel):
    id: str
    kind: str | None = None
    inferred_kind: str | None = None
    x0: float
    y0: float
    x1: float
    y1: float
    fill: str | None = None
    fill_opacity: float = 0.0
    stroke: str | None = None
    stroke_opacity: float = 0.0
    font_size: float | None = None
    parent: str | None = None
    visible: bool = True
    # Extra (design 5.3 lists z-index among the probed attributes).
    z_index: float = 0.0
    arrow_endpoints: tuple[Point, Point] | None = None
    axes_basis: tuple[Point, Point, Point] | None = None


class Snapshot(BaseModel):
    beat: int
    t: float
    objects: list[ObjBox]
    camera_frame: tuple[float, float, float, float] | None = None


class ProbeResult(BaseModel):
    snapshots: list[Snapshot]
    tagged: bool


class ProbeError(Exception):
    """The probe could not measure the scene (scene error, timeout, no output)."""


# Appended AFTER the scene code so user line numbers in tracebacks are
# unchanged and `VideoScene` already exists when the footer runs. Every name
# is prefixed `_probe` to stay out of the scene module's namespace.
_PROBE_FOOTER = r'''

# ---- AniMind geometry probe (appended; not part of the scene) ----
import json as _probe_json
import traceback as _probe_traceback

from manim import ManimColor as _ProbeManimColor
from manim import Scene as _ProbeScene
from manim import (
    Arrow as _ProbeArrow, Axes as _ProbeAxes, Group as _ProbeGroup, ImageMobject as _ProbeImage,
    Line as _ProbeLine, MathTex as _ProbeMathTex, Paragraph as _ProbeParagraph,
    SVGMobject as _ProbeSVG, Tex as _ProbeTex, Text as _ProbeText, VGroup as _ProbeVGroup,
    VMobject as _ProbeVMobject,
)

_PROBE_OUT = __PROBE_OUT__
_probe_snapshots = []
_probe_seen_tag = [False]


def _probe_f(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def _probe_has_points(m):
    try:
        return len(m.points) > 0
    except Exception:
        return False


def _probe_hex(color):
    if color is None:
        return None
    try:
        return _ProbeManimColor(color).to_hex()
    except Exception:
        return None


def _probe_paint(m):
    """(fill hex, fill opacity, stroke hex, stroke opacity) over m's family.

    Opacity is the max over family members that have points, so a group or a
    Text (whose own points are empty) reports what is actually drawn. A stroke
    of width 0 draws nothing, so its opacity counts as 0.
    """
    try:
        family = m.get_family()
    except Exception:
        family = [m]
    drawn = [x for x in family if _probe_has_points(x)]
    if not drawn:
        drawn = [m]
    fill = stroke = None
    fill_op = stroke_op = 0.0
    for x in drawn:
        if hasattr(x, "get_fill_opacity") and hasattr(x, "get_stroke_width"):
            try:
                f_op = _probe_f(x.get_fill_opacity())
                s_op = _probe_f(x.get_stroke_opacity())
                if _probe_f(x.get_stroke_width()) <= 0:
                    s_op = 0.0
            except Exception:
                f_op, s_op = 0.0, 0.0
            if fill is None or f_op > fill_op:
                try:
                    fill = _probe_hex(x.get_fill_color())
                except Exception:
                    pass
            if stroke is None or s_op > stroke_op:
                try:
                    stroke = _probe_hex(x.get_stroke_color())
                except Exception:
                    pass
            fill_op = max(fill_op, f_op)
            stroke_op = max(stroke_op, s_op)
        else:
            # Non-vectorised mobjects (images, Mobject): opacity + colour only.
            op = 1.0
            for getter in ("get_opacity", "get_fill_opacity"):
                if hasattr(x, getter):
                    try:
                        op = _probe_f(getattr(x, getter)(), 1.0)
                        break
                    except Exception:
                        pass
            if fill is None:
                try:
                    fill = _probe_hex(x.get_color())
                except Exception:
                    pass
            fill_op = max(fill_op, op)
    return fill, fill_op, stroke, stroke_op


def _probe_infer_kind(m):
    if isinstance(m, (_ProbeText, _ProbeParagraph, _ProbeTex, _ProbeMathTex)):
        return "text"
    if isinstance(m, (_ProbeSVG, _ProbeImage)):
        return "asset"
    if isinstance(m, (_ProbeArrow, _ProbeLine, _ProbeGroup, _ProbeVGroup)):
        return None
    if isinstance(m, _ProbeVMobject) and _probe_has_points(m):
        return "shape"
    return None


def _probe_box(m, obj_id, kind, parent):
    try:
        x0 = _probe_f(m.get_left()[0])
        x1 = _probe_f(m.get_right()[0])
        y0 = _probe_f(m.get_bottom()[1])
        y1 = _probe_f(m.get_top()[1])
    except Exception:
        x0 = x1 = y0 = y1 = 0.0
    fill, fill_op, stroke, stroke_op = _probe_paint(m)
    try:
        fs = getattr(m, "font_size", None)
    except Exception:
        fs = None
    font_size = None if fs is None else _probe_f(fs, None)
    visible = max(fill_op, stroke_op) > 0.01 and not (
        (x1 - x0) < 1e-3 and (y1 - y0) < 1e-3
    )
    geometry = {}
    if isinstance(m, _ProbeArrow) and m.has_tip():
        geometry["arrow_endpoints"] = [m.get_start().tolist(), m.get_end().tolist()]
    if kind == "axes" and isinstance(m, _ProbeAxes):
        geometry["axes_basis"] = [m.c2p(x, y).tolist() for x, y in ((0, 0), (1, 0), (0, 1))]
    return {
        "id": str(obj_id),
        "kind": None if kind is None else str(kind),
        "inferred_kind": _probe_infer_kind(m) if kind is None else None,
        "x0": x0, "y0": y0, "x1": x1, "y1": y1,
        "fill": fill, "fill_opacity": fill_op,
        "stroke": stroke, "stroke_opacity": stroke_op,
        "font_size": font_size,
        "parent": parent,
        "visible": bool(visible),
        "z_index": _probe_f(getattr(m, "z_index", 0.0)),
        **geometry,
    }


def _probe_top_level(scene):
    out, seen = [], set()
    for m in list(scene.mobjects) + list(getattr(scene, "foreground_mobjects", [])):
        if id(m) not in seen:
            seen.add(id(m))
            out.append(m)
    return out


def _probe_snapshot(scene):
    top = _probe_top_level(scene)
    tagged, seen = [], set()

    def walk(m, parent):
        if id(m) in seen:
            return
        seen.add(id(m))
        spec_id = getattr(m, "spec_id", None)
        if spec_id is not None:
            tagged.append(_probe_box(m, spec_id, getattr(m, "spec_kind", None), parent))
            parent = str(spec_id)
        for sub in getattr(m, "submobjects", []) or []:
            walk(sub, parent)

    for m in top:
        walk(m, None)
    if tagged:
        _probe_seen_tag[0] = True
    untagged = [_probe_box(m, "m%d" % i, None, None) for i, m in enumerate(top)]
    beat = getattr(scene, "spec_beat", 0)
    try:
        beat = int(beat)
    except Exception:
        beat = 0
    snap = {
        "beat": beat,
        "t": _probe_f(scene.time),
        "tagged_objects": tagged,
        "untagged_objects": untagged,
    }
    frame = getattr(scene.camera, "frame", None)
    if frame is not None:
        snap["camera_frame"] = [float(frame.get_left()[0]), float(frame.get_bottom()[1]),
                                float(frame.get_right()[0]), float(frame.get_top()[1])]
    _probe_snapshots.append(snap)


def _probe_write(error=None):
    is_tagged = _probe_seen_tag[0]
    key = "tagged_objects" if is_tagged else "untagged_objects"
    payload = {
        "tagged": is_tagged,
        "snapshots": [
            {"beat": s["beat"], "t": s["t"], "objects": s[key],
             "camera_frame": s.get("camera_frame")}
            for s in _probe_snapshots
        ],
    }
    if error is not None:
        payload["error"] = error
    with open(_PROBE_OUT, "w", encoding="utf-8") as fh:
        _probe_json.dump(payload, fh)


def _probe_wrap_rest(original):
    def wrapper(self, *args, **kwargs):
        depth = getattr(self, "_probe_depth", 0)
        self._probe_depth = depth + 1
        try:
            return original(self, *args, **kwargs)
        finally:
            self._probe_depth = depth
            # wait() calls play(); only the outermost call is a rest state.
            if depth == 0:
                _probe_snapshot(self)
    wrapper.__name__ = getattr(original, "__name__", "wrapper")
    wrapper.__doc__ = getattr(original, "__doc__", None)
    return wrapper


_ProbeScene.play = _probe_wrap_rest(_ProbeScene.play)
_ProbeScene.wait = _probe_wrap_rest(_ProbeScene.wait)

if "VideoScene" in globals():
    _probe_original_construct = VideoScene.construct

    def _probe_construct(self):
        try:
            _probe_original_construct(self)
        except BaseException as exc:
            _probe_write(
                error="".join(
                    _probe_traceback.format_exception_only(type(exc), exc)
                ).strip()
            )
            raise
        _probe_snapshot(self)
        _probe_write()

    VideoScene.construct = _probe_construct
'''


def build_probe_module(code: str, out_path: Path) -> str:
    """Scene code followed by the probe footer that writes to ``out_path``."""
    footer = _PROBE_FOOTER.replace("__PROBE_OUT__", repr(str(out_path)))
    return code.rstrip("\n") + "\n" + footer


def _reap(proc: asyncio.subprocess.Process) -> None:
    """Last-resort, non-blocking reap of a killed child."""
    try:
        os.waitpid(proc.pid, os.WNOHANG)
    except (ChildProcessError, OSError):
        pass


async def _kill_bounded(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    try:
        proc.kill()
    except ProcessLookupError:
        return
    try:
        await asyncio.wait_for(proc.wait(), _KILL_WAIT_S)
    except Exception:
        _reap(proc)


async def probe_scene(code: str, work_dir: Path, timeout_s: float = 60) -> ProbeResult:
    """Measure the scene's real geometry with a Manim dry run.

    Writes ``probe_scene.py`` and ``probe.json`` into ``work_dir``. Raises
    ``ProbeError`` if the scene raises, the run times out, or no probe output
    is produced. Every wait on the subprocess is bounded.
    """
    if not isinstance(code, str) or not code.strip():
        raise ProbeError("Geometry probe: scene code is empty")
    work_dir = Path(work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    out_path = work_dir / PROBE_JSON
    out_path.unlink(missing_ok=True)
    py_file = work_dir / PROBE_SCENE_FILE
    py_file.write_text(
        build_probe_module(normalize_manim_code(code), out_path), encoding="utf-8"
    )
    media_dir = work_dir / _PROBE_MEDIA_DIR

    cmd = [
        sys.executable, "-m", "manim", "render",
        "--dry_run", "-ql",
        "--media_dir", str(media_dir),
        str(py_file), "VideoScene",
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            stdin=asyncio.subprocess.DEVNULL,
            cwd=str(work_dir),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout_s)
        except asyncio.TimeoutError:
            await _kill_bounded(proc)
            raise ProbeError(f"Geometry probe timed out after {timeout_s:g}s") from None
        except BaseException:
            # Cancellation: never leave the child running.
            await _kill_bounded(proc)
            raise
    finally:
        shutil.rmtree(media_dir, ignore_errors=True)

    output = stdout.decode(errors="replace")[-_OUTPUT_TAIL_CHARS:]
    payload = None
    if out_path.is_file():
        try:
            payload = json.loads(out_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProbeError(f"Geometry probe wrote unreadable {PROBE_JSON}: {exc}") from exc

    if isinstance(payload, dict) and payload.get("error"):
        raise ProbeError(f"Scene raised during probe: {payload['error']}\n{output}")
    if proc.returncode != 0:
        raise ProbeError(f"Geometry probe failed (exit {proc.returncode}):\n{output}")
    if payload is None:
        raise ProbeError(f"Geometry probe produced no {PROBE_JSON}:\n{output}")
    try:
        return ProbeResult.model_validate(payload)
    except ValueError as exc:
        raise ProbeError(f"Geometry probe output is malformed: {exc}") from exc
