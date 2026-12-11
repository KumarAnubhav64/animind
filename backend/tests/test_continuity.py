"""Tests for cross-scene visual state extraction."""

import json

from app.schemas.spec import SceneSpec


def _make_spec(actions: list[dict]) -> str:
    spec = SceneSpec(
        title="Test",
        beats=[{"description": "beat", "actions": actions}],
    )
    return spec.model_dump_json()


def test_extract_visual_state_empty():
    from app.services.production_service import _extract_visual_state
    assert _extract_visual_state(None) == ""
    assert _extract_visual_state("invalid json") == ""


def test_extract_visual_state_with_objects():
    from app.services.production_service import _extract_visual_state
    spec_json = _make_spec([
        {"op": "add_shape", "id": "circle1", "shape": "circle", "color": "blue", "at": [-3.0, 0.0]},
        {"op": "add_axes", "id": "axes1", "x_range": [-3, 3, 1], "y_range": [-2, 2, 1], "region": "right"},
        {"op": "add_equation", "id": "eq1", "tex": "A = \\pi r^2", "color": "purple", "at": [0.0, -2.0]},
    ])
    state = _extract_visual_state(spec_json)
    assert "circle" in state
    assert "blue" in state
    assert "axes" in state
    assert "equation" in state
    assert "purple" in state
    assert "A = \\pi r^2" in state


def test_extract_visual_state_tracks_removals():
    from app.services.production_service import _extract_visual_state
    spec_json = _make_spec([
        {"op": "add_shape", "id": "c1", "shape": "circle", "color": "blue"},
        {"op": "add_shape", "id": "s1", "shape": "square", "color": "red"},
        {"op": "remove", "target": "c1"},
    ])
    state = _extract_visual_state(spec_json)
    assert "c1" not in state
    assert "s1" in state


def test_extract_visual_state_remove_all():
    from app.services.production_service import _extract_visual_state
    spec_json = _make_spec([
        {"op": "add_shape", "id": "c1", "shape": "circle", "color": "blue"},
        {"op": "remove", "target": "all"},
    ])
    state = _extract_visual_state(spec_json)
    assert "clean slate" in state


def test_extract_visual_state_transform():
    from app.services.production_service import _extract_visual_state
    spec_json = _make_spec([
        {"op": "add_text", "id": "label1", "text": "step 1"},
        {"op": "transform", "id": "label1", "tex": "A = \\pi r^2"},
    ])
    state = _extract_visual_state(spec_json)
    # transform updates tex; text is still present (from add_text)
    assert "A = \\pi r^2" in state
    assert "label1" in state


def test_extract_visual_state_position_tracking():
    from app.services.production_service import _extract_visual_state
    spec_json = _make_spec([
        {"op": "add_shape", "id": "d1", "shape": "dot", "color": "red", "at": [-3.0, 1.5]},
        {"op": "add_shape", "id": "d2", "shape": "dot", "color": "green", "region": "right"},
    ])
    state = _extract_visual_state(spec_json)
    assert "(-3.0, 1.5)" in state
    assert "in right" in state


def test_extract_visual_state_expr_tracking():
    from app.services.production_service import _extract_visual_state
    spec_json = _make_spec([
        {"op": "add_axes", "id": "g", "x_range": [0, 6, 1], "y_range": [-1, 1, 1], "expr": "sin(x)"},
    ])
    state = _extract_visual_state(spec_json)
    assert "sin(x)" in state


def test_continuity_context_with_spec():
    """Test the full _continuity_context with a mock Scene."""
    from app.services.production_service import _continuity_context

    class FakeScene:
        idx = 0
        title = "The Ring"
        spec_json = _make_spec([
            {"op": "add_shape", "id": "ring", "shape": "ring", "color": "orange", "at": [-3.0, 0.0]},
            {"op": "add_axes", "id": "axes", "x_range": [-3, 3, 1], "y_range": [-2, 2, 1], "at": [3.0, 0.0]},
        ])
        visual_description = None
        narration = "We peel the circle into concentric rings."

    ctx = _continuity_context(FakeScene())
    assert "Scene 1 (The Ring)" in ctx
    assert "ring" in ctx
    assert "orange" in ctx
    assert "axes" in ctx
    assert "Concept:" in ctx
    assert "peel the circle" in ctx


class _FakeScene:
    def __init__(self, idx, title, spec_json=None):
        self.idx = idx
        self.title = title
        self.spec_json = spec_json
        self.visual_description = None
        self.narration = None


def test_recent_specs_text_empty_when_no_specs():
    from app.services.production_service import _recent_specs_text
    assert _recent_specs_text([_FakeScene(0, "A"), _FakeScene(1, "B")]) == ""
    assert _recent_specs_text([]) == ""


def test_recent_specs_text_takes_last_window_in_order():
    from app.services.production_service import _recent_specs_text

    scenes = [
        _FakeScene(0, "A", '{"title": "A", "beats": []}'),
        _FakeScene(1, "B", '{"title": "B", "beats": []}'),
        _FakeScene(2, "C", '{"title": "C", "beats": []}'),
    ]
    text = _recent_specs_text(scenes, window=2)
    assert 'Scene 2 — "B" (spec JSON)' in text
    assert 'Scene 3 — "C" (spec JSON)' in text
    assert "A" not in text or text.index('Scene 2') < text.index('Scene 3')
    # window=1 keeps only the most recent
    text1 = _recent_specs_text(scenes, window=1)
    assert 'Scene 3 — "C"' in text1
    assert "Scene 2" not in text1


def test_recent_specs_text_sorts_by_idx():
    from app.services.production_service import _recent_specs_text

    scenes = [
        _FakeScene(5, "Later", '{"title": "Later", "beats": []}'),
        _FakeScene(3, "Earlier", '{"title": "Earlier", "beats": []}'),
    ]
    text = _recent_specs_text(scenes, window=2)
    assert text.index("Earlier") < text.index("Later")


def test_compact_spec_rejects_invalid_json():
    from app.services.production_service import _compact_spec
    assert _compact_spec("") == ""
    assert "nonsense" in _compact_spec("nonsense", max_chars=100)


def test_compact_spec_truncates_over_budget():
    from app.services.production_service import _compact_spec

    raw = _make_spec(
        [{"op": "add_text", "id": f"t{i}", "text": "word " * 8} for i in range(15)]
    )
    out = _compact_spec(raw, max_chars=120)
    assert len(out) <= 120
    assert "truncated" in out


def test_compact_spec_round_trips_when_under_budget():
    from app.services.production_service import _compact_spec

    raw = '{"title": "T", "layout": {"regions": []}, "beats": []}'
    out = _compact_spec(raw, max_chars=2600)
    # model_dump_json round-trip: same semantic content, compact single line
    assert "truncated" not in out
    assert '"title"' in out


def test_spec_coder_prompt_includes_recent_specs():
    from app.prompts.spec_coder import spec_coder_user_prompt

    prompt = spec_coder_user_prompt(
        "S2", "narr", "vis", 10.0, recent_specs='{"title": "S1", "beats": []}'
    )
    assert "MOST RECENT SCENE SPEC(S)" in prompt
    assert '"title": "S1"' in prompt
    # absent when nothing is provided
    plain = spec_coder_user_prompt("S2", "narr", "vis", 10.0)
    assert "MOST RECENT SCENE SPEC(S)" not in plain


def test_coder_prompt_includes_recent_specs():
    from app.prompts.coder import coder_user_prompt

    prompt = coder_user_prompt(
        "S2", "narr", "vis", 10.0, recent_specs='{"title": "S1", "beats": []}'
    )
    assert "MOST RECENT SCENE SPEC(S)" in prompt
    assert '"title": "S1"' in prompt
    plain = coder_user_prompt("S2", "narr", "vis", 10.0)
    assert "MOST RECENT SCENE SPEC(S)" not in plain
