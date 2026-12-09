import pytest

from app.workflow.registry import Registry
from app.workflow.types import NodeType, Workflow, WorkflowEdge, WorkflowNode
from app.workflow.validator import ValidationIssue, validate_workflow


def _mk(type_, label, scope, *, kind="graph", requires=(), produces=(), branches=("next",), loop_limits=None):
    attrs = dict(
        type=type_, label=label, category="x", scope=scope, kind=kind,
        requires=requires, produces=produces, branches=branches,
        loop_limits=loop_limits or {},
    )

    async def run(self, state, params, ctx):
        return {}

    return type(f"Fake_{type_}", (NodeType,), {**attrs, "run": run})


@pytest.fixture
def reg():
    r = Registry()
    for c in [
        _mk("topic_input", "Topic Input", "studio"),
        _mk("producer_review", "Producer Review", "studio", branches=("approved", "revise"),
            loop_limits={"revise": "max_revisions"}),
        _mk("storyboard_gate", "Storyboard Gate", "project", kind="orchestrated"),
        _mk("for_each_scene", "For Each Scene", "project", kind="orchestrated",
            branches=("each", "all_ready", "some_failed")),
        _mk("stitch", "Stitch", "project", kind="orchestrated", branches=()),
        _mk("fail_project", "Fail Project", "project", kind="orchestrated", branches=()),
        _mk("voiceover", "Voiceover", "scene", produces=("audio_path",)),
        _mk("spec_coder", "Spec Coder", "scene", produces=("code", "spec_json")),
        _mk("render", "Render", "scene", requires=("code",), produces=("error",), branches=("ok", "error", "error_spec", "gave_up"),
            loop_limits={"error": "max_attempts", "error_spec": "max_attempts"}),
        _mk("fixer", "Fixer", "scene", requires=("code", "error"), produces=("code",)),
        _mk("merge", "Merge", "scene", branches=("ok", "failed")),
        _mk("vision_qa", "Vision QA", "scene", branches=("pass", "reject", "gave_up"),
            loop_limits={"reject": "max_attempts"}),
        _mk("accept_scene", "Accept Scene", "scene", branches=()),
        _mk("fail_scene", "Fail Scene", "scene", branches=()),
    ]:
        r.register(c)
    return r


def good() -> Workflow:
    sc = lambda i, t: WorkflowNode(id=i, type=t, parent="loop")
    nodes = [
        WorkflowNode(id="topic", type="topic_input"),
        WorkflowNode(id="review", type="producer_review"),
        WorkflowNode(id="gate", type="storyboard_gate"),
        WorkflowNode(id="loop", type="for_each_scene"),
        WorkflowNode(id="stitch", type="stitch"),
        WorkflowNode(id="failp", type="fail_project"),
        sc("vo", "voiceover"), sc("spec", "spec_coder"), sc("render", "render"),
        sc("fix", "fixer"), sc("merge", "merge"), sc("qa", "vision_qa"),
        sc("acc", "accept_scene"), sc("fails", "fail_scene"),
    ]
    E = [
        ("topic", "next", "review"), ("review", "approved", "gate"), ("review", "revise", "topic"),
        ("gate", "next", "loop"), ("loop", "each", "vo"), ("loop", "all_ready", "stitch"),
        ("loop", "some_failed", "failp"),
        ("vo", "next", "spec"), ("spec", "next", "render"),
        ("render", "ok", "merge"), ("render", "error", "fix"), ("render", "error_spec", "spec"),
        ("render", "gave_up", "fails"), ("fix", "next", "render"),
        ("merge", "ok", "qa"), ("merge", "failed", "fails"),
        ("qa", "pass", "acc"), ("qa", "reject", "spec"), ("qa", "gave_up", "fails"),
    ]
    edges = [WorkflowEdge(id=f"e{i}", source=s, source_branch=b, target=t) for i, (s, b, t) in enumerate(E)]
    return Workflow(name="t", nodes=nodes, edges=edges)


def codes(issues):
    return [i.code for i in issues]


def drop_edge(wf, src, branch):
    wf.edges = [e for e in wf.edges if not (e.source == src and e.source_branch == branch)]


def test_valid_workflow_has_no_issues(reg):
    assert validate_workflow(good(), reg) == []


def test_unknown_type(reg):
    wf = good()
    wf.nodes.append(WorkflowNode(id="x", type="nope"))
    issues = validate_workflow(wf, reg)
    assert [i for i in issues if i.code == "unknown_type"][0].node_id == "x"
    assert not any(i.code in ("branch_unconnected", "missing_input") and i.node_id == "x" for i in issues)


def test_unknown_branch(reg):
    wf = good()
    wf.edges[0].source_branch = "bogus"
    issues = validate_workflow(wf, reg)
    assert any(i.code == "unknown_branch" and i.edge_id == "e0" for i in issues)


def test_edge_out_of_terminal_is_unknown_branch(reg):
    wf = good()
    wf.edges.append(WorkflowEdge(id="eT", source="acc", source_branch="next", target="vo"))
    assert any(i.code == "unknown_branch" and i.edge_id == "eT" for i in validate_workflow(wf, reg))


def test_cardinality_duplicate_topic_input(reg):
    wf = good()
    wf.nodes.append(WorkflowNode(id="topic2", type="topic_input"))
    assert "cardinality" in codes(validate_workflow(wf, reg))


def test_cardinality_missing_fail_scene(reg):
    wf = good()
    wf.nodes = [n for n in wf.nodes if n.id != "fails"]
    wf.edges = [e for e in wf.edges if e.target != "fails"]
    issues = validate_workflow(wf, reg)
    assert any(i.code == "cardinality" and "fail_scene" in i.message for i in issues)


def test_scope_scene_node_outside_group(reg):
    wf = good()
    wf.node("vo").parent = None
    assert any(i.code == "scope" and i.node_id == "vo" for i in validate_workflow(wf, reg))


def test_scope_studio_node_inside_group(reg):
    wf = good()
    wf.node("review").parent = "loop"
    assert any(i.code == "scope" and i.node_id == "review" for i in validate_workflow(wf, reg))


def test_scope_edge_crossing_group_boundary(reg):
    wf = good()
    wf.edges.append(WorkflowEdge(id="eX", source="review", source_branch="approved", target="vo"))
    assert any(i.code == "scope" and i.edge_id == "eX" for i in validate_workflow(wf, reg))


def test_branch_unconnected(reg):
    wf = good()
    drop_edge(wf, "qa", "gave_up")
    assert any(i.code == "branch_unconnected" and i.node_id == "qa" for i in validate_workflow(wf, reg))


def test_branch_multi(reg):
    wf = good()
    wf.edges.append(WorkflowEdge(id="eM", source="vo", source_branch="next", target="render"))
    assert any(i.code == "branch_multi" and i.node_id == "vo" for i in validate_workflow(wf, reg))


def test_unreachable(reg):
    wf = good()
    wf.nodes.append(WorkflowNode(id="orphan", type="merge", parent="loop"))
    wf.edges += [
        WorkflowEdge(id="o1", source="orphan", source_branch="ok", target="acc"),
        WorkflowEdge(id="o2", source="orphan", source_branch="failed", target="fails"),
    ]
    issues = validate_workflow(wf, reg)
    assert [i.node_id for i in issues if i.code == "unreachable"] == ["orphan"]


def test_missing_code_producer_rejected(reg):
    wf = good()
    drop_edge(wf, "vo", "next")
    drop_edge(wf, "loop", "each")
    wf.edges.append(WorkflowEdge(id="n1", source="loop", source_branch="each", target="vo"))
    wf.edges.append(WorkflowEdge(id="n2", source="vo", source_branch="next", target="render"))
    wf.nodes = [n for n in wf.nodes if n.id != "spec"]
    wf.edges = [e for e in wf.edges if "spec" not in (e.source, e.target)]
    issues = validate_workflow(wf, reg)
    mi = [i for i in issues if i.code == "missing_input" and i.node_id == "render"]
    assert mi and "code" in mi[0].message
    assert mi[0].message == "Render needs code — connect a node that produces it first"


def test_missing_input_fixer_requires_error_only_after_render(reg):
    wf = good()
    # fixer reached directly from voiceover: lacks code and error
    wf.edges = [e for e in wf.edges if not (e.source == "vo")]
    wf.edges.append(WorkflowEdge(id="n1", source="vo", source_branch="next", target="fix"))
    issues = [i for i in validate_workflow(wf, reg) if i.code == "missing_input" and i.node_id == "fix"]
    assert len(issues) == 2


def test_unbounded_cycle_rejected(reg):
    wf = good()
    # render.ok -> voiceover closes a loop on a branch that has no loop limit
    wf.edges = [e for e in wf.edges if not (e.source == "render" and e.source_branch == "ok")]
    wf.edges.append(WorkflowEdge(id="c2", source="render", source_branch="ok", target="vo"))
    issues = validate_workflow(wf, reg)
    assert {i.node_id for i in issues if i.code == "unbounded_cycle"} >= {"vo", "spec", "render"}


def test_bounded_cycle_via_loop_branch_accepted(reg):
    assert not any(i.code == "unbounded_cycle" for i in validate_workflow(good(), reg))


def test_all_issues_returned_and_sorted(reg):
    wf = good()
    drop_edge(wf, "qa", "gave_up")
    wf.node("vo").parent = None
    wf.nodes.append(WorkflowNode(id="x", type="nope"))
    issues = validate_workflow(wf, reg)
    assert {"branch_unconnected", "scope", "unknown_type"} <= set(codes(issues))
    keys = [(i.code, i.node_id or "", i.edge_id or "") for i in issues]
    assert keys == sorted(keys)
    assert all(isinstance(i, ValidationIssue) for i in issues)
