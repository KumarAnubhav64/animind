from io import BytesIO
import wave

import numpy as np

from app.agents import tts
from app.config import Settings


def test_default_kokoro_synthesizes_pcm_without_groq(monkeypatch, tmp_path):
    settings = Settings(_env_file=None, groq_api_key="", kokoro_model_dir=tmp_path)
    monkeypatch.setattr(tts, "get_settings", lambda: settings)

    class Model:
        def create(self, text, *, voice, speed, lang):
            assert (text, voice, speed, lang) == ("Depth increases.", "af_heart", 0.9, "en-us")
            return np.array([-1.2, 0.0, 1.2]), 24000

    def load(directory):
        assert directory == tmp_path
        return Model()

    monkeypatch.setattr(tts, "_load_kokoro", load)

    with wave.open(BytesIO(tts.synthesize_speech("Depth increases."))) as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 24000)
        assert np.frombuffer(wav.readframes(3), dtype="<i2").tolist() == [-32767, 0, 32767]


def test_provider_defaults_and_saved_voice_override():
    local = Settings(_env_file=None, tts_provider="kokoro")
    groq = Settings(_env_file=None, tts_provider="groq")
    assert tts.speech_model_and_voice(local, "autumn") == ("kokoro-82m-int8", "af_heart")
    assert tts.speech_model_and_voice(local, "af_sarah") == ("kokoro-82m-int8", "af_sarah")
    assert tts.speech_model_and_voice(groq, None) == (groq.tts_model, "autumn")
    assert tts.speech_model_and_voice(groq, "diana") == (groq.tts_model, "diana")
