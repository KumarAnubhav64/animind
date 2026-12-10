import asyncio

import pytest

from app.agents import scene_graph, studio_graph
from app.pipeline.spec_compiler import compile_spec
from app.prompts.spec_coder_kits import KITS_EXAMPLES, SPEC_CODER_KITS_SYSTEM_PROMPT
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes.spec_coder_kits import SpecCoderKitsNode


def test_prompt_catalogue_and_examples():
    assert "key_points" not in SPEC_CODER_KITS_SYSTEM_PROMPT
    assert "envelope" in SPEC_CODER_KITS_SYSTEM_PROMPT
    for example in KITS_EXAMPLES:
        spec = SceneSpecV2.model_validate(example)
        assert spec.validate_ids() == []
        assert "_kit_tile" in compile_spec(spec, mode="v2")


@pytest.mark.parametrize("response", ["exception", "invalid", "valid"])
def test_spec_coder_kits_never_calls_raw_codegen(monkeypatch, response):
    async def structured(*args, **kwargs):
        if response == "exception":
            raise RuntimeError("provider unavailable")
        if response == "invalid":
            return SceneSpecV2(title="Missing layout", beats=[])
        return SceneSpecV2.model_validate(KITS_EXAMPLES[0])

    async def raw(*args, **kwargs):
        pytest.fail("Kits must not generate raw code")

    monkeypatch.setattr(studio_graph, "structured_call", structured)
    monkeypatch.setattr(scene_graph, "generate_code", raw)
    monkeypatch.setattr(scene_graph, "spec_llm", lambda: object())
    node = SpecCoderKitsNode()
    state = {"scene_id": "scene", "project_id": "project", "title": "Test",
             "narration": "A test narration.", "visual_description": ""}
    result = asyncio.run(node.run(state, {}, None))
    assert node.choose_branch(result, {}, None) == ("next" if response == "valid" else "failed")
    assert result["spec_path"] is (response == "valid")
