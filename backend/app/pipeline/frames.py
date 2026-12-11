"""Frame extraction for visual critique. Downscaled aggressively: the critic
only needs composition/overlap signals, not pixels."""

import asyncio
import tempfile
from pathlib import Path
from typing import Callable

# A sample snaps to the stillest moment within this share of the scene around it,
# so QA never judges a half-drawn transition (text mid-Write, a shape mid-fade).
SETTLE_WINDOW = 0.08
SETTLE_STEPS = 4
SETTLE_GAP = 0.25  # seconds between the two frames whose difference measures motion


def settled_times(targets: list[float], duration: float, motion: Callable[[float], float]) -> list[float]:
    """Move each target time to the nearby moment with the least on-screen motion.

    Ties go to the candidate closest to the target, so a still scene keeps its
    evenly spaced samples.
    """
    window = duration * SETTLE_WINDOW
    latest = max(0.0, duration - SETTLE_GAP - 0.05)
    chosen = []
    for target in targets:
        candidates = sorted({
            min(max(target + window * k / SETTLE_STEPS, 0.0), latest)
            for k in range(-SETTLE_STEPS, SETTLE_STEPS + 1)
        }, key=lambda time: abs(time - target))
        chosen.append(min(candidates, key=lambda time: (round(motion(time), 3), abs(time - target))))
    return chosen


def _motion_profile(video_path: Path) -> Callable[[float], float] | None:
    """On-screen change per SETTLE_GAP, from one low-resolution grayscale ffmpeg pass."""
    import subprocess

    import numpy as np

    width, height, fps = 96, 54, 1.0 / SETTLE_GAP
    try:
        raw = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", str(video_path), "-vf",
             f"fps={fps},scale={width}:{height},format=gray", "-f", "rawvideo", "-"],
            capture_output=True, check=True, timeout=60,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, height, width).astype(np.float32)
    if len(frames) < 2:
        return None
    change = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))

    def motion(time: float) -> float:
        return float(change[min(max(int(time * fps), 0), len(change) - 1)])

    return motion


async def extract_frames(
    video_path: str | Path,
    count: int = 3,
    width: int = 480,
    out_dir: str | Path | None = None,
) -> list[Path]:
    """Grab `count` evenly-spaced frames, scaled to `width` px JPEGs."""
    video_path = Path(video_path)
    out_dir = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="frames_"))
    out_dir.mkdir(parents=True, exist_ok=True)

    from moviepy import VideoFileClip

    def _extract() -> list[Path]:
        clip = VideoFileClip(str(video_path))
        try:
            duration = clip.duration or 0
            paths: list[Path] = []
            if count <= 1:
                sample_times = [duration * 0.5]
            else:
                # Sample the opening, middle, and closing composition so QA
                # can judge the visual payoff without increasing frame count.
                sample_times = [
                    duration * (0.05 + 0.9 * i / (count - 1))
                    for i in range(count)
                ]
            import PIL.Image

            if duration > 1.0:
                motion = _motion_profile(video_path)
                if motion is not None:
                    sample_times = settled_times(sample_times, duration, motion)
            for i, t in enumerate(sample_times):
                t = min(max(t, 0.0), max(0.0, duration - 0.05))
                frame = clip.get_frame(t)

                img = PIL.Image.fromarray(frame)
                ratio = width / img.width
                img = img.resize((width, int(img.height * ratio)))
                p = out_dir / f"frame_{i}.jpg"
                img.save(p, "JPEG", quality=60)
                paths.append(p)
            return paths
        finally:
            clip.close()

    return await asyncio.to_thread(_extract)
