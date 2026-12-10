"""Narration cues and timing budgets shared by the scene workflows."""
from __future__ import annotations

import re
from io import BytesIO
from typing import TYPE_CHECKING, TypedDict
import wave

if TYPE_CHECKING:
    from app.schemas.spec import SceneSpec

TITLE_SECONDS = 2.0
INTRO_SECONDS = 3.2
BETWEEN_CUES = 0.75
END_HOLD = 1.2
WORDS_PER_SECOND = 2.6
MAX_CUES = 6


class NarrationCue(TypedDict):
    text: str
    start: float
    end: float


def split_narration(narration: str) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+|\n+", narration.strip())
    sentences = [sentence.strip() for sentence in sentences if sentence.strip()]
    count = min(len(sentences), MAX_CUES)
    return [
        " ".join(sentences[len(sentences) * i // count:len(sentences) * (i + 1) // count])
        for i in range(count)
    ]


def _timeline(texts: list[str], lengths: list[float]) -> tuple[list[NarrationCue], float]:
    cues: list[NarrationCue] = []
    start = INTRO_SECONDS
    for text, length in zip(texts, lengths, strict=True):
        end = start + length
        cues.append({"text": text, "start": start, "end": end})
        start = end + BETWEEN_CUES
    return cues, (cues[-1]["end"] + END_HOLD if cues else 8.0)


def estimated_timeline(narration: str) -> tuple[list[NarrationCue], float]:
    texts = split_narration(narration)
    return _timeline(texts, [max(0.8, len(text.split()) / WORDS_PER_SECOND) for text in texts])


def whole_audio_timeline(narration: str, duration: float) -> list[NarrationCue]:
    """Estimate cue boundaries if the provider can only deliver a single take."""
    texts = split_narration(narration)
    counts = [len(text.split()) for text in texts]
    consumed = 0
    cues: list[NarrationCue] = []
    total = sum(counts)
    for text, count in zip(texts, counts, strict=True):
        start = duration * consumed / total
        consumed += count
        cues.append({"text": text, "start": start, "end": duration * consumed / total})
    return cues


def assemble_narration(texts: list[str], clips: list[bytes]) -> tuple[bytes, list[NarrationCue], float]:
    """Join provider PCM WAVs with reading pauses and measure the actual samples."""
    samples = []
    pcm_format = None
    for data in clips:
        with wave.open(BytesIO(data)) as clip:
            fmt = (clip.getnchannels(), clip.getsampwidth(), clip.getframerate())
            pcm = clip.readframes(clip.getnframes())
        if not pcm or fmt[1] < 2 or (pcm_format is not None and fmt != pcm_format):
            raise ValueError("narration clips must use a consistent, non-empty PCM format")
        pcm_format = fmt
        samples.append(pcm)
    if pcm_format is None:
        raise ValueError("no narration clips")
    channels, width, rate = pcm_format
    frame_bytes = channels * width
    cues, duration = _timeline(texts, [len(pcm) / frame_bytes / rate for pcm in samples])
    output = BytesIO()
    with wave.open(output, "wb") as joined:
        joined.setparams((channels, width, rate, 0, "NONE", "not compressed"))
        for cue, pcm in zip(cues, samples, strict=True):
            joined.writeframes(bytes((round(cue["start"] * rate) - joined.tell()) * frame_bytes))
            joined.writeframes(pcm)
        joined.writeframes(bytes((round(duration * rate) - joined.tell()) * frame_bytes))
    return output.getvalue(), cues, duration


def pace_spec(spec: SceneSpec, cues: list[NarrationCue], duration: float | None) -> SceneSpec:
    if not cues or not duration or duration <= TITLE_SECONDS or not spec.beats:
        return spec
    # Each cue owns its trailing pause. Interpolate boundaries when the kit
    # has more reveals than phrases; combine adjacent phrases for fewer reveals.
    boundaries = [TITLE_SECONDS, *(max(TITLE_SECONDS, cue["start"] - BETWEEN_CUES) for cue in cues[1:]), duration]
    count = len(spec.beats)
    ordered = [beat.narration_cue for beat in spec.beats]
    if (ordered[0] == 1
            and all(cue is not None and 1 <= cue <= len(cues) for cue in ordered)
            and ordered == sorted(ordered)):
        ends = []
        start = TITLE_SECONDS
        offset = 0
        while offset < count:
            last = offset + 1
            while last < count and ordered[last] == ordered[offset]:
                last += 1
            end = boundaries[ordered[last] - 1] if last < count else duration
            ends.extend(start + (end - start) * step / (last - offset)
                        for step in range(1, last - offset + 1))
            start, offset = end, last
    else:
        ends = []
        for index in range(1, count):
            lower, fraction = divmod(index * len(cues), count)
            ends.append(boundaries[lower] + (boundaries[lower + 1] - boundaries[lower]) * fraction / count)
        ends.append(duration)
    return spec.model_copy(update={"beat_ends": ends})


def cue_prompt(cues: list[NarrationCue]) -> str:
    if not cues:
        return ""
    lines = [
        f"Cue {index}, {cue['start']:.2f}–{cue['end']:.2f}s: {cue['text']}"
        for index, cue in enumerate(cues, 1)
    ]
    return (
        "\n\nNarration cues in time order. Introduce each relevant visual just before its cue "
        "and hold it through the spoken explanation. Use the pauses for transitions.\n"
        + "\n".join(lines)
    )
