from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import Lock
import wave

from groq import Groq

from app.pipeline.speakable import speakable
from app.config import Settings, get_settings

KOKORO_MODEL = "kokoro-v1.0.int8.onnx"
KOKORO_VOICES = "voices-v1.0.bin"
# Resolve previously saved Groq voice selections when running them on Kokoro.
_LEGACY_VOICES = {
    "autumn": "af_heart", "diana": "af_bella", "hannah": "af_nicole",
    "austin": "am_adam", "daniel": "am_michael", "troy": "am_fenrir",
}
_KOKORO_LOCK = Lock()


def speech_model_and_voice(settings: Settings, voice: str | None) -> tuple[str, str]:
    if settings.tts_provider == "groq":
        return settings.tts_model, voice or "autumn"
    return "kokoro-82m-int8", _LEGACY_VOICES.get(voice, voice) if voice else "af_heart"


@lru_cache(maxsize=1)
def _load_kokoro(directory: Path):
    model = directory / KOKORO_MODEL
    voices = directory / KOKORO_VOICES
    if not (model.is_file() and voices.is_file()):
        raise FileNotFoundError(
            f"Kokoro model files are missing from {directory}. Run "
            "python scripts/install_kokoro.py from the backend directory."
        )

    from kokoro_onnx import Kokoro

    return Kokoro(str(model), str(voices))


def _synthesize_kokoro(directory: Path, voice: str, text: str) -> bytes:
    # The cached model and eSpeak phonemizer are shared across scene workers.
    with _KOKORO_LOCK:
        model = _load_kokoro(directory.expanduser())
        samples, rate = model.create(text, voice=voice, speed=0.9, lang="en-us")
    if not samples.size:
        raise ValueError("Kokoro returned empty narration")
    pcm = (samples.clip(-1.0, 1.0) * 32767).astype("<i2")
    result = BytesIO()
    with wave.open(result, "wb") as output:
        output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        output.writeframes(pcm.tobytes())
    return result.getvalue()


def synthesize_speech(text: str) -> bytes:
    """Synthesize narration to PCM WAV bytes for the shared pacing pipeline."""
    s = get_settings()
    model, voice = speech_model_and_voice(s, s.tts_voice)
    text = speakable(text)  # audio only: captions keep the original symbols
    if s.tts_provider == "kokoro":
        return _synthesize_kokoro(s.kokoro_model_dir, voice, text)
    with Groq(api_key=s.groq_api_key, timeout=25, max_retries=0) as client:
        return client.audio.speech.create(
            model=model,
            voice=voice,
            input=text,
            response_format="wav",
        ).read()
