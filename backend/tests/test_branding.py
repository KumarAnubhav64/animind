import asyncio
import subprocess
from pathlib import Path

import pytest
from imageio_ffmpeg import get_ffmpeg_exe

from app.pipeline import branding
from app.pipeline.video import _stitch_ffmpeg


def _clip(path: Path, seconds: float, *, audio: bool, size: str = "320x180") -> str:
    args = [get_ffmpeg_exe(), "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c=black:s={size}:d={seconds}:r=24"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=d={seconds}", "-shortest", "-c:a", "aac"]
    subprocess.run([*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return str(path)


def _probe(path: Path) -> tuple[float, list[str]]:
    from moviepy import VideoFileClip

    with VideoFileClip(str(path)) as clip:
        return clip.duration, [clip.size, clip.audio is not None]


def test_final_video_opens_with_intro_ends_with_thanks_and_marks_the_scenes(tmp_path):
    intro = _clip(tmp_path / "intro.mp4", 1, audio=True, size="640x360")
    scene_one = _clip(tmp_path / "one.mp4", 2, audio=True)
    muted_scene = _clip(tmp_path / "two.mp4", 1.5, audio=False)
    outro = _clip(tmp_path / "outro.mp4", 1, audio=True, size="640x360")
    out = tmp_path / "final.mp4"

    total = _stitch_ffmpeg([scene_one, muted_scene], out, intro=intro, outro=outro,
                           watermark=str(branding.WATERMARK_PNG))

    assert total == pytest.approx(5.5, abs=0.1)
    duration, (size, has_audio) = _probe(out)
    assert duration == pytest.approx(5.5, abs=0.2)
    assert list(size) == [320, 180]  # scenes set the frame size, not the brand clips
    assert has_audio


def test_watermark_is_a_small_translucent_corner_mark(tmp_path):
    scene = _clip(tmp_path / "scene.mp4", 1, audio=True, size="1280x720")
    out = tmp_path / "final.mp4"
    _stitch_ffmpeg([scene], out, watermark=str(branding.WATERMARK_PNG))
    frame = tmp_path / "frame.png"
    subprocess.run([get_ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", "0.5", "-i", str(out),
                    "-frames:v", "1", str(frame)], check=True)
    from PIL import Image

    image = Image.open(frame).convert("RGB")
    marked = [(x, y) for x in range(0, 1280, 4) for y in range(0, 720, 4)
              if max(image.getpixel((x, y))) > 40]
    assert marked, "the watermark is missing"
    assert min(x for x, _ in marked) > 1280 * 0.8 and min(y for _, y in marked) > 720 * 0.8
    brightest = max(max(image.getpixel(point)) for point in marked)
    assert brightest < 200  # translucent: the bright orange cat is dimmed over black


def test_long_titles_are_wrapped_to_two_lines():
    lines = branding._title_lines("How compound interest makes money grow faster than simple interest every year")
    assert len(lines) == 2 and lines[-1].endswith("…")
    assert branding._title_lines("   ") == ["AniMind"]


def test_brand_clips_are_rendered_once_and_reused(tmp_path, monkeypatch):
    renders = []

    async def render(code, work, media):
        renders.append(code)
        work.mkdir(parents=True, exist_ok=True)
        return True, "", _clip(work / "scene.mp4", 1, audio=False)

    monkeypatch.setattr(branding, "render_manim", render)
    first = asyncio.run(branding.brand_clips("Tides", tmp_path / "p", tmp_path / "shared"))
    again = asyncio.run(branding.brand_clips("Tides", tmp_path / "p", tmp_path / "shared"))
    assert first == again and all(path and path.is_file() for path in first)
    assert len(renders) == 2  # one intro and one ending, reused the second time
    assert "Tides" in renders[0] and "Thank you for watching!" in renders[1]
    assert _probe(first[0])[1][1]  # brand clips carry a silent audio track


def test_a_brand_clip_that_fails_to_render_is_skipped(tmp_path, monkeypatch):
    async def render(code, work, media):
        return False, "boom", None

    monkeypatch.setattr(branding, "render_manim", render)
    assert asyncio.run(branding.brand_clips("Tides", tmp_path / "p", tmp_path / "s")) == (None, None)


def test_branding_can_be_switched_off(isolated_storage, monkeypatch):
    from app.config import get_settings
    from app.services import production_service

    monkeypatch.setenv("ANIMIND_BRANDING", "false")
    get_settings.cache_clear()
    assert asyncio.run(production_service._branding("missing")) == {}
