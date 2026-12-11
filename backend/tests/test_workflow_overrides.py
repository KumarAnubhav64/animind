import asyncio

from app.config import get_settings, settings_overlay
from app.workflow.overrides import prompt_override, prompt_overrides


def test_overlay_overrides_and_restores():
    assert get_settings().max_scene_retries == 5
    with settings_overlay(max_scene_retries=2):
        assert get_settings().max_scene_retries == 2
    assert get_settings().max_scene_retries == 5


def test_overlay_nests_and_is_task_local():
    async def run(n):
        with settings_overlay(max_scene_retries=n):
            await asyncio.sleep(0.01)
            return get_settings().max_scene_retries

    async def main():
        with settings_overlay(max_scene_retries=9):
            with settings_overlay(coder_model="inner"):
                assert get_settings().max_scene_retries == 9
                assert get_settings().coder_model == "inner"
            return await asyncio.gather(run(1), run(2))

    assert asyncio.run(main()) == [1, 2]


def test_overlay_visible_in_to_thread():
    async def main():
        with settings_overlay(coder_model="thr"):
            return await asyncio.to_thread(lambda: get_settings().coder_model)

    assert asyncio.run(main()) == "thr"


def test_cache_clear_still_resets_base(monkeypatch):
    monkeypatch.setenv("ANIMIND_MAX_SCENES", "7")
    get_settings.cache_clear()
    try:
        assert get_settings().max_scenes == 7
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_prompt_override_default_and_override():
    assert prompt_override("k", "dflt") == "dflt"
    with prompt_overrides({"k": "over", "z": None}):
        assert prompt_override("k", "dflt") == "over"
        assert prompt_override("z", "dz") == "dz"
        with prompt_overrides({"j": "J"}):
            assert prompt_override("k", "d") == "over"
            assert prompt_override("j", "d") == "J"
    assert prompt_override("k", "dflt") == "dflt"


def test_coder_llm_follows_model_overlay():
    from app.agents.llm import coder_llm

    base = get_settings().coder_model
    with settings_overlay(coder_model="m-x"):
        assert coder_llm().model_name == "m-x"
    assert coder_llm().model_name == base


def test_planner_llm_follows_model_overlay():
    from app.agents.llm import planner_llm

    base = get_settings().planner_model
    with settings_overlay(planner_model="p-x"):
        assert planner_llm().model_name == "p-x"
    assert planner_llm().model_name == base


def test_spec_llm_follows_model_overlay():
    from app.agents.llm import spec_llm

    base = get_settings().coder_model
    with settings_overlay(coder_model="s-x"):
        assert spec_llm().model_name == "s-x"
    assert spec_llm().model_name == base


def test_fallback_llm_follows_model_overlay():
    from app.agents.llm import fallback_llm

    base = get_settings().fallback_model
    with settings_overlay(fallback_model="f-x"):
        assert fallback_llm().model_name == "f-x"
    assert fallback_llm().model_name == base


def test_overlay_rejects_unknown_key():
    import pytest

    with pytest.raises(ValueError, match="max_scene_retrys"):
        with settings_overlay(max_scene_retrys=2):
            pass
