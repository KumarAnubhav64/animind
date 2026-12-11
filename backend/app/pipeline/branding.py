"""Intro, thank-you ending and corner watermark for every new final video.

The mascot (assets/mascot/cat.svg) opens and closes the video, and a small
translucent copy (cat.png) sits in one corner of every explanation scene.
"""
from __future__ import annotations

import hashlib
import logging
import shutil
import subprocess
import textwrap
from pathlib import Path

from app.pipeline.renderer import render_manim

logger = logging.getLogger(__name__)

MASCOT_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "mascot"
MASCOT_SVG = MASCOT_DIR / "cat.svg"
WATERMARK_PNG = MASCOT_DIR / "cat.png"
BACKGROUND = "#1c1c1c"
BRAND_SECONDS = 4.0

# Watermark: about 9% of the frame height, 55% opaque, bottom-right corner.
WATERMARK_HEIGHT = 0.09
WATERMARK_OPACITY = 0.55
WATERMARK_MARGIN = 0.02


def _title_lines(title: str, width: int = 32, max_lines: int = 2) -> list[str]:
    lines = textwrap.wrap(" ".join(title.split()), width) or ["AniMind"]
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(" .,;:") + "…"
    return lines


def intro_code(title: str) -> str:
    lines = _title_lines(title)
    return f'''from manim import *

class VideoScene(Scene):
    def construct(self):
        self.camera.background_color = "{BACKGROUND}"
        cat = SVGMobject({str(MASCOT_SVG)!r}).set_height(2.6).move_to(UP * 1.1)
        title = VGroup(*[Text(line, font_size=46, weight=BOLD) for line in {lines!r}])
        title.arrange(DOWN, buff=0.15).next_to(cat, DOWN, buff=0.45)
        brand = Text("AniMind explains", font_size=24, color="#F7AE5E").next_to(title, DOWN, buff=0.3)
        self.play(GrowFromCenter(cat), run_time=0.8)
        self.play(Wiggle(cat, scale_value=1.08, rotation_angle=0.06), Write(title), run_time=1.4)
        self.play(FadeIn(brand, shift=UP * 0.2), run_time=0.5)
        self.wait(0.8)
        self.play(FadeOut(VGroup(cat, title, brand)), run_time=0.5)
'''


def outro_code() -> str:
    return f'''from manim import *

class VideoScene(Scene):
    def construct(self):
        self.camera.background_color = "{BACKGROUND}"
        cat = SVGMobject({str(MASCOT_SVG)!r}).set_height(2.6).move_to(UP * 1.0)
        thanks = Text("Thank you for watching!", font_size=50, weight=BOLD).next_to(cat, DOWN, buff=0.45)
        brand = Text("Made with AniMind", font_size=24, color="#F7AE5E").next_to(thanks, DOWN, buff=0.3)
        self.play(FadeIn(cat, shift=UP * 0.4), run_time=0.7)
        self.play(Write(thanks), Wiggle(cat, scale_value=1.08, rotation_angle=0.08), run_time=1.4)
        self.play(FadeIn(brand, shift=UP * 0.2), run_time=0.5)
        self.wait(1.4)
'''


def _with_silent_audio(video: Path, out: Path) -> Path:
    from imageio_ffmpeg import get_ffmpeg_exe

    subprocess.run(
        [get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(video),
         "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest",
         "-c:v", "copy", "-c:a", "aac", str(out)],
        check=True, capture_output=True,
    )
    return out


async def _render_clip(code: str, cache_dir: Path, name: str) -> Path | None:
    key = hashlib.sha256((code + MASCOT_SVG.read_text()).encode()).hexdigest()[:12]
    out = cache_dir / f"{name}-{key}.mp4"
    if out.is_file():
        return out
    work = cache_dir / f".{name}-work"
    ok, error, video = await render_manim(code, work, work)
    if not ok or not video:
        logger.warning("branding %s did not render: %s", name, error[-500:])
        return None
    clip = _with_silent_audio(Path(video), out)
    shutil.rmtree(work, ignore_errors=True)
    return clip


async def brand_clips(title: str, project_dir: Path, shared_dir: Path) -> tuple[Path | None, Path | None]:
    """Render (or reuse) the intro for this title and the shared thank-you ending.
    A clip that fails to render is skipped; the video is still published."""
    project_dir.mkdir(parents=True, exist_ok=True)
    shared_dir.mkdir(parents=True, exist_ok=True)
    try:
        intro = await _render_clip(intro_code(title), project_dir, "intro")
    except Exception:  # noqa: BLE001
        logger.exception("branding intro failed")
        intro = None
    try:
        outro = await _render_clip(outro_code(), shared_dir, "outro")
    except Exception:  # noqa: BLE001
        logger.exception("branding outro failed")
        outro = None
    return intro, outro
