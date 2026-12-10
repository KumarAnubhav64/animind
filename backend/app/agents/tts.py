from groq import Groq

from app.config import get_settings


def synthesize_speech(text: str) -> bytes:
    """Synthesize narration to WAV bytes via the configured Groq model."""
    s = get_settings()
    with Groq(api_key=s.groq_api_key, timeout=25, max_retries=0) as client:
        return client.audio.speech.create(
            model=s.tts_model,
            voice=s.tts_voice,
            input=text,
            response_format="wav",
        ).read()
