import pytest

from app.workflow.registry import Registry
from app.workflow.types import NodeContext, NodeType, ParamSpec, Workflow, WorkflowEdge, WorkflowNode


class _Demo(NodeType):
    type = "demo"
    label = "Demo"
    category = "test"
    scope = "scene"
    branches = ("next", "retry")
    loop_limits = {"retry": "max_retries"}
    params = (
        ParamSpec(name="max_retries", type="int", default=2, label="Max", min=0, max=5, settings_key="MAX_R"),
        ParamSpec(name="mode", type="select", default="a", label="Mode", options=["a", "b"], prompt_key="mode_prompt"),
        ParamSpec(name="note", type="text", default=None, label="Note", prompt_key="note_prompt"),
    )

    async def run(self, state, params, ctx):
        return {}


def test_workflow_roundtrip_json():
    wf = Workflow(
        name="w",
        nodes=[WorkflowNode(id="a", type="demo"), WorkflowNode(id="b", type="demo", parent="a")],
        edges=[WorkflowEdge(id="e1", source="a", target="b")],
    )
    again = Workflow.model_validate_json(wf.model_dump_json())
    assert again == wf
    assert again.node("a").type == "demo"
    assert [e.id for e in again.out_edges("a")] == ["e1"]
    assert [n.id for n in again.children("a")] == ["b"]
    assert again.edges[0].source_branch == "next"


def test_resolve_params_fills_defaults_and_rejects_unknown():
    assert _Demo.resolve_params({}) == {"max_retries": 2, "mode": "a", "note": None}
    assert _Demo.resolve_params({"mode": "b"})["mode"] == "b"
    assert _Demo.resolve_params({"mode": None})["mode"] == "a"
    with pytest.raises(ValueError):
        _Demo.resolve_params({"bogus": 1})
    with pytest.raises(ValueError):
        _Demo.resolve_params({"mode": "zzz"})


def test_resolve_params_clamps_int():
    assert _Demo.resolve_params({"max_retries": 99})["max_retries"] == 5
    assert _Demo.resolve_params({"max_retries": -3})["max_retries"] == 0


def test_settings_overrides_and_prompt_map_from_param_specs():
    p = _Demo.resolve_params({"max_retries": 3})
    assert _Demo.settings_overrides(p) == {"MAX_R": 3}
    assert _Demo.prompt_map(p) == {"mode_prompt": "a", "note_prompt": None}


def test_register_duplicate_type_raises():
    reg = Registry()
    reg.register(_Demo)
    assert reg.get("demo") is _Demo
    assert reg.all() == [_Demo]
    with pytest.raises(ValueError):
        reg.register(_Demo)
    with pytest.raises(KeyError):
        reg.get("nope")


def test_describe_lists_branches_and_params():
    d = _Demo.describe()
    assert d["type"] == "demo"
    assert d["branches"] == ["next", "retry"]
    assert d["loop_limits"] == {"retry": "max_retries"}
    assert [p["name"] for p in d["params"]] == ["max_retries", "mode", "note"]
    assert d["params"][0]["settings_key"] == "MAX_R"
    for k in ("label", "category", "scope", "kind", "requires", "produces"):
        assert k in d


def test_node_context_and_defaults():
    ctx = NodeContext(graph_node_id="a", visit=1, project_id=None, scene_id=None, workdir=None)
    n = _Demo()
    assert n.choose_branch({}, {}, ctx) == "next"
    assert n.artifacts({}, ctx) == {}
