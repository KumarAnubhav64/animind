import pytest

from app.pipeline.speakable import speakable


@pytest.mark.parametrize(("text", "spoken"), [
    ("The balance is $133.10.", "The balance is 133 dollars and 10 cents."),
    ("Start with $100 at 10%.", "Start with 100 dollars at 10 percent."),
    ("A = P(1 + r)^n", "A equals P times, 1 plus r, to the power of n"),
    ("100 × 1.1^3 ≈ 133.1", "100 times 1.1 cubed is about 133.1"),
    (r"\frac{a}{b} = x^2", "a over b equals x squared"),
    ("It weighs 1500 kg × 9.8 m/s^2.", "It weighs 1500 kilograms times 9.8 metres per second squared."),
    ("1.5 m^3 of water at 1000 kg/m^3", "1.5 cubic metres of water at 1000 kilograms per cubic metre"),
    ("$133.10 - $130 = $3.10", "133 dollars and 10 cents minus 130 dollars equals 3 dollars and 10 cents"),
])
def test_formulas_become_words(text, spoken):
    assert speakable(text) == spoken


@pytest.mark.parametrize("text", [
    "The year-three balance grows because interest earns interest.",
    "Water pushes up and/or sideways, so the hull floats.",
    "Binary search halves the list each step.",
])
def test_plain_prose_is_unchanged(text):
    assert speakable(text) == text


def test_tts_speaks_the_words_not_the_symbols(monkeypatch):
    from app.agents import tts

    spoken = []
    monkeypatch.setattr(tts, "_synthesize_kokoro", lambda directory, voice, text: spoken.append(text) or b"")
    monkeypatch.setattr(tts, "get_settings", lambda: type("S", (), {
        "tts_provider": "kokoro", "tts_voice": None, "kokoro_model_dir": None})())
    tts.synthesize_speech("Year three: $133.10 = 100 × 1.1^3.")
    assert spoken == ["Year three: 133 dollars and 10 cents equals 100 times 1.1 cubed."]
