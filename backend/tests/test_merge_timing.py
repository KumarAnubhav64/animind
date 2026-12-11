import pytest

from app.pipeline.video import MAX_SPEEDUP, merge_timing


def test_short_animation_holds_for_the_narration():
    assert merge_timing(15.0, 18.2) == (1.0, 18.2)


def test_slightly_long_animation_is_sped_up_to_fit():
    speed, duration = merge_timing(21.0, 18.2)
    assert duration == pytest.approx(18.2) and speed == pytest.approx(21.0 / 18.2)


def test_long_animation_is_never_cut_off():
    speed, duration = merge_timing(27.0, 18.2)
    assert speed == MAX_SPEEDUP and duration == pytest.approx(27.0 / MAX_SPEEDUP)
