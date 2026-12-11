from app.pipeline.frames import settled_times


def test_samples_move_off_a_transition_to_a_still_moment():
    # Motion between 4.5 s and 5.5 s (a Write), still elsewhere.
    motion = lambda time: 9.0 if 4.5 <= time <= 5.5 else 0.0
    [time] = settled_times([5.0], 20.0, motion)
    assert not 4.5 <= time <= 5.5 and abs(time - 5.0) <= 20.0 * 0.08


def test_a_still_scene_keeps_its_even_samples():
    assert settled_times([1.0, 10.0, 19.0], 20.0, lambda time: 0.0) == [1.0, 10.0, 19.0]


def test_samples_stay_inside_the_video():
    times = settled_times([0.0, 19.9], 20.0, lambda time: 1.0 / (1.0 + time))
    assert all(0.0 <= time <= 20.0 - 0.25 for time in times)
