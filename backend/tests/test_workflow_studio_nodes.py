import asyncio

import pytest

from app.config import get_settings, settings_overlay
from app.workflow.nodes.director import DirectorNode
from app.workflow.nodes.fail_project import FailProjectNode
from app.workflow.nodes.for_each_scene import ForEachSceneNode
from app.workflow.nodes.producer_review import ProducerReviewNode
from app.workflow.nodes.researcher import ResearcherNode
from app.workflow.nodes.stitch import StitchNode
from app.workflow.nodes.storyboard_gate import StoryboardGateNode
from app.workflow.nodes.topic_input import TopicInputNode
from app.workflow.nodes.writer import WriterNode
from app.workflow.overrides import prompt_overrides
from app.workflow.types import NodeContext


def ctx(visit=1):
    return NodeContext(graph_node_id="n", visit=visit)


def test_producer_review_branches():
    n = ProducerReviewNode()
    p = {"max_revisions": 2}
    assert n.choose_branch({"approved": True}, p, ctx(1)) == "approved"
    assert n.choose_branch({"approved": False}, p, ctx(1)) == "revise"
    assert n.choose_branch({"approved": False}, p, ctx(3)) == "approved"


def test_producer_review_sets_revisions_from_visit(monkeypatch):
    async def fake(state):
        return {"approved": False, "issues": ["x"]}

    monkeypatch.setattr("app.workflow.nodes.producer_review.review_node", fake)
    out = asyncio.run(ProducerReviewNode().run({}, {"max_revisions": 2}, ctx(2)))
    assert out == {"approved": False, "issues": ["x"], "revisions": 2}


def test_researcher_disabled_via_param(monkeypatch):
    called = []

    async def fake(*a, **k):
        called.append(1)
        return {"x": 1}

    monkeypatch.setattr("app.agents.researcher.research_topic", fake)
    state = {"topic": "t", "audience_level": "a", "subject": None, "project_id": None}
    params = ResearcherNode.resolve_params({"enabled": False})
    with settings_overlay(**ResearcherNode.settings_overrides(params)):
        out = asyncio.run(ResearcherNode().run(state, params, ctx()))
    assert out == {"research_brief": None}
    assert not called


def test_writer_prompt_override_used(monkeypatch):
    seen = {}

    async def fake_structured(llm, messages, schema, **k):
        seen["system"] = messages[0][1]
        from app.prompts.writer import ScriptOutline

        return ScriptOutline.model_construct(key_ideas=[])

    monkeypatch.setattr("app.agents.studio_graph.structured_call", fake_structured)
    monkeypatch.setattr("app.agents.studio_graph.planner_llm", lambda: None)
    monkeypatch.setattr(
        "app.agents.studio_graph.ScriptOutline", __import__("app.prompts.writer", fromlist=["x"]).ScriptOutline
    )
    state = {"topic": "t", "audience_level": "a", "subject": None, "project_id": None, "research_brief": None}
    params = WriterNode.resolve_params({"system_prompt": "CUSTOM"})
    with prompt_overrides(WriterNode.prompt_map(params)):
        asyncio.run(WriterNode().run(state, params, ctx()))
    assert seen["system"] == "CUSTOM"


def test_writer_model_param_applies_overlay(monkeypatch):
    seen = {}

    async def fake(state):
        seen["model"] = get_settings().planner_model
        return {"outline": {}}

    monkeypatch.setattr("app.workflow.nodes.writer.write_node", fake)
    params = WriterNode.resolve_params({"model": "foo/bar"})
    with settings_overlay(**WriterNode.settings_overrides(params)):
        asyncio.run(WriterNode().run({}, params, ctx()))
    assert seen["model"] == "foo/bar"


def test_orchestrated_nodes_refuse_run():
    for cls in (StoryboardGateNode, ForEachSceneNode, StitchNode, FailProjectNode):
        assert cls.kind == "orchestrated"
        with pytest.raises(NotImplementedError):
            asyncio.run(cls().run({}, {}, ctx()))


def test_metadata():
    assert TopicInputNode.legacy_name == "start" and TopicInputNode.scope == "studio"
    assert DirectorNode.produces == ("storyboard", "issues")
    assert ForEachSceneNode.branches == ("each", "all_ready", "some_failed")
    assert ProducerReviewNode.loop_limits == {"revise": "max_revisions"}
    assert ForEachSceneNode.resolve_params({"max_scenes": 99})["max_scenes"] == 8
    assert WriterNode().artifacts({}, ctx()) == {}
