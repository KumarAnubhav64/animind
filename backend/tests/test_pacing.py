import asyncio
from io import BytesIO
import wave

import pytest

from app.agents import scene_graph, studio_graph
from app.pipeline.geometry_probe import probe_scene
from app.pipeline.kits.draft import KitDraft
from app.pipeline.pacing import INTRO_SECONDS, TITLE_SECONDS, assemble_narration, pace_spec
from app.pipeline.spec_compiler import compile_spec
from app.schemas.spec import SceneSpecV2


def wav_for(seconds: float) -> bytes:
    data = BytesIO()
    with wave.open(data, "wb") as output:
        output.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        output.writeframes(b"\x01\x00" * round(8000 * seconds))
    return data.getvalue()


def test_wav_cues_measure_real_samples_and_hold_between_phrases():
    data, cues, duration = assemble_narration(["First.", "Second."], [wav_for(1), wav_for(2)])
    assert cues[0]["start"] == INTRO_SECONDS
    assert cues[0]["end"] - cues[0]["start"] == 1
    assert cues[1]["start"] > cues[0]["end"]
    assert cues[1]["end"] - cues[1]["start"] == pytest.approx(2)
    assert duration > cues[1]["end"]
    with wave.open(BytesIO(data)) as joined:
        assert joined.getnframes() / joined.getframerate() == pytest.approx(duration)


def test_voiceover_keeps_timed_captions_on_quota(monkeypatch, tmp_path):
    monkeypatch.setattr(scene_graph, "scene_dir", lambda *args: tmp_path)
    def unavailable(_text):
        raise RuntimeError("429 rate limit")

    monkeypatch.setattr(scene_graph, "synthesize_speech", unavailable)
    result = asyncio.run(scene_graph.synth_tts({
        "project_id": "p", "scene_id": "s", "narration": "Explain this. Then show that.",
    }))
    assert result["muted"]
    assert len(result["narration_cues"]) == 2
    assert result["narration_cues"][-1]["end"] < result["audio_duration"]


def test_producer_requests_revision_when_director_exceeds_budget(monkeypatch):
    async def must_not_call(*_args, **_kwargs):
        pytest.fail("an over-limit storyboard can be rejected locally")

    monkeypatch.setattr(studio_graph, "structured_call", must_not_call)
    result = asyncio.run(studio_graph.review_node({
        "scene_limit": 1, "storyboard": {"scenes": [{}, {}]},
    }))
    assert not result["approved"]
    assert "at most 1" in result["issues"][0]


def test_saved_timing_survives_recompile_and_provider_schema_stays_small():
    spec = KitDraft(kit="pipeline", slots={
        "steps": [{"label": "First"}, {"label": "Second"}],
    }).to_spec("Flow", 12)
    _, cues, duration = assemble_narration(["First.", "Second."], [wav_for(2), wav_for(4)])
    paced = pace_spec(spec, cues, duration)
    restored = SceneSpecV2.model_validate_json(paced.dump_clean_json())
    assert restored.beat_ends == [cues[0]["end"], duration]
    assert compile_spec(restored, duration, "v2") == compile_spec(paced, duration, "v2")
    assert "beat_ends" not in SceneSpecV2.model_json_schema()["properties"]
    assert "narration hold" in compile_spec(paced, duration, "v2")


@pytest.mark.render
def test_paced_render_holds_each_beat_in_its_narration_window(tmp_path):
    spec = KitDraft(kit="pipeline", slots={
        "steps": [{"label": "First"}, {"label": "Second"}],
    }).to_spec("Flow", 12)
    _, cues, duration = assemble_narration(["First.", "Second."], [wav_for(2), wav_for(4)])
    paced = pace_spec(spec, cues, duration)
    probe = asyncio.run(probe_scene(compile_spec(paced, duration, "v2"), tmp_path))
    for beat, end in enumerate(paced.beat_ends):
        snapshots = [snap for snap in probe.snapshots if snap.beat == beat]
        assert snapshots[-1].t == pytest.approx(end, abs=0.13)
    assert TITLE_SECONDS < cues[0]["start"]


def test_beat_assignments_can_group_multiple_reveals_with_one_phrase():
    draft = KitDraft(kit="pipeline", slots={"steps": [
        {"label": "First"}, {"label": "Second"}, {"label": "Third"},
    ]}, cue_order=[1, 1, 2])
    _, cues, duration = assemble_narration(["First phrase.", "Second phrase."], [wav_for(4), wav_for(2)])
    paced = pace_spec(draft.to_spec("Flow", None), cues, duration)
    assert paced.beat_ends[0] == pytest.approx((TITLE_SECONDS + cues[0]["end"]) / 2)
    assert paced.beat_ends[1:] == [cues[0]["end"], duration]


def test_fractional_pacing_does_not_emit_a_zero_length_wait():
    spec = KitDraft(kit="pipeline", slots={"steps": [
        {"label": "First"}, {"label": "Second"}, {"label": "Third"},
    ]}).to_spec("Flow", None)
    duration = 17.00318
    paced = spec.model_copy(update={"beat_ends": [7.34125, 11.6543, duration]})
    code = compile_spec(paced, duration, "v2")
    assert "self.wait(0.0)" not in code
    assert code.count("narration hold") == 3
