import asyncio
from pathlib import Path

from moviepy import AudioFileClip, CompositeVideoClip, ImageClip, VideoFileClip

from app.pipeline.pacing import NarrationCue

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]

WORDS_PER_SECOND = 2.6
CAPTION_MAX_WORDS = 6


def _find_font() -> str:
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return f
    return ""


def _caption_chunks(narration: str, max_words: int = CAPTION_MAX_WORDS):
    words = narration.split()
    return [
        " ".join(words[i : i + max_words]) for i in range(0, len(words), max_words)
    ]


def _caption_image(text: str, width: int = 1280, font_size: int = 34):
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(_find_font(), font_size)
    # wrap text to ~90% of frame width
    draw = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) > width * 0.88:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)

    ascent, descent = font.getmetrics()
    line_h = ascent + descent + 6
    img_h = line_h * len(lines) + 24
    img = Image.new("RGBA", (width, img_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = 12
    for ln in lines:
        w = d.textlength(ln, font=font)
        d.text(((width - w) / 2, y), ln, font=font, fill=(255, 255, 255, 255))
        y += line_h

    # semi-transparent rounded backdrop
    bg = Image.new("RGBA", (width, img_h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bg)
    bd.rounded_rectangle((20, 4, width - 20, img_h - 4), radius=10, fill=(0, 0, 0, 160))
    out = Image.alpha_composite(bg, img)
    return out


def _merge_with_captions(
    video_path: str, narration: str, out_path: Path, *,
    cues: list[NarrationCue] | None = None, duration: float | None = None,
) -> float:
    """No-audio fallback: burn narration subtitles over the animation.

    The animation usually runs shorter than the narration, so we hold the last
    frame until the estimated narration ends (mirrors the audio merge behavior).
    """
    video = VideoFileClip(video_path)
    spans = []
    for cue in cues or [{"text": narration, "start": 0.0, "end": len(narration.split()) / WORDS_PER_SECOND}]:
        start = cue["start"]
        count = len(cue["text"].split())
        for chunk in _caption_chunks(cue["text"]):
            length = (cue["end"] - cue["start"]) * len(chunk.split()) / count
            spans.append((chunk, start, length))
            start += length
    est_duration = duration or (spans[-1][1] + spans[-1][2] if spans else video.duration)

    if est_duration > video.duration:
        last_frame = video.get_frame(max(0.0, video.duration - 0.05))
        freeze = (
            ImageClip(last_frame)
            .with_duration(est_duration - video.duration)
            .with_start(video.duration)
        )
        base = CompositeVideoClip([video, freeze]).with_duration(est_duration)
    else:
        base = video

    overlays = []
    for chunk, start, chunk_dur in spans:
        chunk_dur = min(chunk_dur, est_duration - start)
        if chunk_dur <= 0.05:
            break
        img = _caption_image(chunk, width=base.size[0])
        # Position from the bottom in absolute pixels. A relative y value such
        # as 0.82 is the overlay's top edge and can push the caption below the
        # frame when the wrapped text is more than one line.
        caption_y = max(8, base.size[1] - img.height - 24)
        clip = (
            ImageClip(np_array_from_pil(img))
            .with_start(start)
            .with_duration(chunk_dur)
            .with_position(("center", caption_y))
        )
        overlays.append(clip)

    final = CompositeVideoClip([base, *overlays]).with_duration(est_duration)
    final.write_videofile(str(out_path), codec="libx264", logger=None, fps=24)
    duration = final.duration
    video.close()
    base.close()
    final.close()
    for c in overlays:
        c.close()
    return duration


def np_array_from_pil(img):
    import numpy as np

    return np.array(img)


async def merge_with_captions(
    video_path: str, narration: str, out_path: Path, *,
    cues: list[NarrationCue] | None = None, duration: float | None = None,
) -> float:
    return await asyncio.to_thread(
        _merge_with_captions, video_path, narration, out_path, cues=cues, duration=duration,
    )


# An animation that runs past its narration is sped up by at most this much; any
# remainder plays over silence. Trimming it to the audio cut off the scene's ending
# (a half-written label as the last frame).
MAX_SPEEDUP = 1.25


def merge_timing(video_duration: float, audio_duration: float) -> tuple[float, float]:
    """(video speed factor, output duration) so the whole animation and narration play."""
    if video_duration <= audio_duration + 0.25:
        return 1.0, audio_duration
    speed = min(MAX_SPEEDUP, video_duration / audio_duration)
    return speed, max(audio_duration, video_duration / speed)


def _merge(video_path: str, audio_path: str, out_path: Path) -> float:
    """Mux narration onto the scene with ffmpeg: hold the last frame while the
    narration finishes; when the animation is longer, speed it up a little and let
    the rest play over silence, never cutting it off. Calling ffmpeg directly is
    several times faster than re-encoding through MoviePy."""
    import subprocess

    from imageio_ffmpeg import get_ffmpeg_exe

    with VideoFileClip(video_path) as video, AudioFileClip(audio_path) as audio:
        video_duration, audio_duration = video.duration, audio.duration
    speed, duration = merge_timing(video_duration, audio_duration)
    hold = max(0.0, duration - video_duration / speed)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    graph = (f"[0:v]setpts=PTS/{speed:.4f},tpad=stop_mode=clone:stop_duration={hold + 0.1:.3f},"
             f"fps=24,format=yuv420p[v];[1:a]apad=whole_dur={duration:.3f}[a]")
    command = [
        get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", video_path, "-i", audio_path,
        "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-movflags", "+faststart",
        str(out_path),
    ]
    subprocess.run(command, check=True, capture_output=True)
    return duration


async def merge_audio_video(
    video_path: str, audio_path: str, out_path: Path
) -> float:
    return await asyncio.to_thread(_merge, video_path, audio_path, out_path)


def _stitch_ffmpeg(
    scene_paths: list[str], out_path: Path, *, intro: str | None = None,
    outro: str | None = None, watermark: str | None = None,
) -> float | None:
    """Concatenate intro, scenes and ending with ffmpeg, adding silence for clips
    without audio and the corner watermark on the scenes (not on intro or ending).
    Returns None when MoviePy should handle it."""
    import subprocess

    from imageio_ffmpeg import get_ffmpeg_exe

    from app.pipeline.branding import WATERMARK_HEIGHT, WATERMARK_MARGIN, WATERMARK_OPACITY

    clips = [(path, False) for path in ([intro] if intro else [])]
    clips += [(path, True) for path in scene_paths]
    clips += [(path, False) for path in ([outro] if outro else [])]
    durations, has_audio, size = [], [], None
    for path, _ in clips:
        with VideoFileClip(path) as clip:
            size = size or (clip.size if path in scene_paths else None)
            durations.append(clip.duration)
            has_audio.append(clip.audio is not None)
    if size is None:
        return None
    if not all(has_audio) and not (intro or outro or watermark):
        return None
    width, height = size
    inputs, chains = [], []
    for index, (path, _) in enumerate(clips):
        inputs += ["-i", path]
    mark = len(clips)
    if watermark:
        inputs += ["-loop", "1", "-i", watermark]
        side = max(2, int(height * WATERMARK_HEIGHT) // 2 * 2)
        margin = int(height * WATERMARK_MARGIN)
        scene_count = sum(is_scene for _, is_scene in clips)
        chains.append(
            f"[{mark}:v]scale=-2:{side},format=rgba,colorchannelmixer=aa={WATERMARK_OPACITY},"
            f"split={scene_count}" + "".join(f"[wm{i}]" for i in range(scene_count))
        )
    scene_number = 0
    for index, (path, is_scene) in enumerate(clips):
        video = f"[{index}:v]scale={width}:{height},fps=24,format=yuv420p,setsar=1"
        if watermark and is_scene:
            chains.append(f"{video}[base{index}]")
            chains.append(
                f"[base{index}][wm{scene_number}]overlay=W-w-{margin}:H-h-{margin}:shortest=1,"
                f"format=yuv420p[v{index}]"
            )
            scene_number += 1
        else:
            chains.append(f"{video}[v{index}]")
        if has_audio[index]:
            chains.append(f"[{index}:a]aresample=44100,aformat=channel_layouts=stereo[a{index}]")
        else:
            chains.append(
                f"anullsrc=r=44100:cl=stereo,atrim=duration={durations[index]:.3f}[a{index}]"
            )
    joined = "".join(f"[v{i}][a{i}]" for i in range(len(clips)))
    graph = ";".join(chains) + f";{joined}concat=n={len(clips)}:v=1:a=1[v][a]"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [get_ffmpeg_exe(), "-y", "-loglevel", "error", *inputs, "-filter_complex", graph,
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-c:a", "aac", "-movflags", "+faststart", str(out_path)],
        check=True, capture_output=True,
    )
    return sum(durations)


def _stitch(scene_paths: list[str], out_path: Path, **branding) -> float:
    from moviepy import concatenate_videoclips

    fast = _stitch_ffmpeg(scene_paths, out_path, **branding)
    if fast is not None:
        return fast

    clips = [VideoFileClip(p) for p in scene_paths]
    target_size = clips[0].size
    for c in clips:
        c.resize = None  # avoid stale attribute issues
    final = concatenate_videoclips(clips, method="compose")
    final = final.resized(target_size) if final.size != target_size else final
    final.write_videofile(
        str(out_path),
        codec="libx264",
        audio_codec="aac",
        temp_audiofile_path=str(out_path.resolve().parent),
        logger=None,
    )
    duration = final.duration
    for c in clips:
        c.close()
    final.close()
    return duration


async def stitch_scenes(
    scene_paths: list[str], out_path: Path, *, intro: str | None = None,
    outro: str | None = None, watermark: str | None = None,
) -> float:
    return await asyncio.to_thread(
        _stitch, scene_paths, out_path, intro=intro, outro=outro, watermark=watermark,
    )
