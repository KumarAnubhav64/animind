import asyncio
from pathlib import Path

import pytest

from app.config import get_settings
from app.workflow.compiler import RECURSION_LIMIT, RunContext, WorkflowInvalid, compile_scope
from app.workflow.overrides import prompt_override
from app.workflow.registry import Registry
from app.workflow.types import NodeType, ParamSpec, Workflow, WorkflowEdge, WorkflowNode


# --- fake node types -------------------------------------------------------

def _mk(type_, scope, *, kind="graph", branches=("next",), loop_limits=None, params=(), run=None,
        choose=None, artifacts=None):
    async def default_run(self, state, params, ctx):
        return {}

    attrs = dict(
        type=type_, label=type_.title(), category="x", scope=scope, kind=kind,
        branches=branches, loop_limits=loop_limits or {}, params=tuple(params),
        run=run or default_run,
    )
    if choose is not None:
        attrs["choose_branch"] = choose
    if artifacts is not None:
        attrs["artifacts"] = artifacts
    return type(f"Fake_{type_}", (NodeType,), attrs)


async def _orchestrated(self, state, params, ctx):
    raise AssertionError(f"{self.type} must not run inside a compiled graph")


async def _writer_run(self, state, params, ctx):
    return {"storyboard": {"scenes": [state["topic"]]}}


async def _director_run(self, state, params, ctx):
    return {"storyboard": {"scenes": [state["topic"]], "draft": ctx.visit}}


async def _review_run(self, state, params, ctx):
    if ctx.visit >= params["approve_on"]:
        return {"approved": True, "issues": []}
    return {"approved": False, "issues": ["too long"], "revisions": ctx.visit}


def _review_choose(self, merged, params, ctx):
    return "approved" if merged.get("approved") else "revise"


async def _voice_run(self, state, params, ctx):
    if params.get("enabled") is False:
        return {"muted": True}
    return {"audio_path": f"{ctx.scene_id}.wav"}


async def _spec_run(self, state, params, ctx):
    return {"code": "spec-code", "spec_json": "{}"}


async def _render_run(self, state, params, ctx):
    if ctx.visit <= params["fail_until"]:
        return {"error": f"boom {ctx.visit}", "video_path": None}
    return {"error": None, "video_path": f"{ctx.graph_node_id}.mp4"}


def _render_choose(self, merged, params, ctx):
    if merged.get("error") is None:
        return "ok"
    if ctx.visit >= params["max_attempts"]:
        return "gave_up"
    return "error"


def _render_artifacts(self, merged, ctx):
    v = merged.get("video_path")
    return {"video": v} if v else {}


async def _fix_run(self, state, params, ctx):
    return {"code": f"fixed {ctx.visit}", "attempts": ctx.visit}


async def _accept_run(self, state, params, ctx):
    return {"status": "ready"}


async def _fail_run(self, state, params, ctx):
    return {"status": "failed"}


async def _settings_probe_run(self, state, params, ctx):
    return {
        "context": f"{get_settings().max_scenes}|{prompt_override('probe.prompt', 'default')}",
    }


async def _explode_run(self, state, params, ctx):
    raise RuntimeError("x" * 3000)


async def _hang_run(self, state, params, ctx):
    await asyncio.Event().wait()
    return {}


@pytest.fixture
def reg():
    r = Registry()
    for c in [
        _mk("topic_input", "studio"),
        _mk("writer", "studio", run=_writer_run),
        _mk("director", "studio", run=_director_run),
        _mk("producer_review", "studio", branches=("approved", "revise"),
            loop_limits={"revise": "max_revisions"},
            params=[ParamSpec(name="max_revisions", type="int", default=2, label="Max"),
                    ParamSpec(name="approve_on", type="int", default=1, label="Approve on visit")],
            run=_review_run, choose=_review_choose),
        _mk("storyboard_gate", "project", kind="orchestrated", run=_orchestrated),
        _mk("for_each_scene", "project", kind="orchestrated",
            branches=("each", "all_ready", "some_failed"), run=_orchestrated),
        _mk("stitch", "project", kind="orchestrated", branches=(), run=_orchestrated),
        _mk("fail_project", "project", kind="orchestrated", branches=(), run=_orchestrated),
        _mk("voiceover", "scene", run=_voice_run,
            params=[ParamSpec(name="enabled", type="bool", default=True, label="Enabled")]),
        _mk("spec_coder", "scene", run=_spec_run),
        _mk("render", "scene", branches=("ok", "gave_up", "error"),
            loop_limits={"error": "max_attempts"},
            params=[ParamSpec(name="max_attempts", type="int", default=5, label="Max", min=1, max=10),
                    ParamSpec(name="fail_until", type="int", default=0, label="Fail until")],
            run=_render_run, choose=_render_choose, artifacts=_render_artifacts),
        _mk("fixer", "scene", run=_fix_run),
        _mk("settings_probe", "scene", run=_settings_probe_run,
            params=[ParamSpec(name="scenes", type="int", default=None, label="Scenes", settings_key="max_scenes"),
                    ParamSpec(name="prompt", type="text", default=None, label="Prompt", prompt_key="probe.prompt")]),
        _mk("explode", "scene", run=_explode_run),
        _mk("hang", "scene", run=_hang_run),
        _mk("accept_scene", "scene", branches=(), run=_accept_run),
        _mk("fail_scene", "scene", branches=(), run=_fail_run),
    ]:
        r.register(c)
    return r


# --- workflow builder ------------------------------------------------------

def _wf(scene_nodes, scene_edges, *, studio_review=True) -> Workflow:
    """Full (valid) workflow; scene_nodes are (id, type[, params]), scene entry is the first one."""
    nodes = [
        WorkflowNode(id="topic", type="topic_input"),
        WorkflowNode(id="writer", type="writer"),
        WorkflowNode(id="gate", type="storyboard_gate"),
        WorkflowNode(id="loop", type="for_each_scene"),
        WorkflowNode(id="stitch", type="stitch"),
        WorkflowNode(id="failp", type="fail_project"),
    ]
    E = [("topic", "next", "writer")]
    if studio_review:
        nodes.append(WorkflowNode(id="review", type="producer_review"))
        E += [("writer", "next", "review"), ("review", "approved", "gate"), ("review", "revise", "writer")]
    else:
        E += [("writer", "next", "gate")]
    E += [("gate", "next", "loop"), ("loop", "each", scene_nodes[0][0]),
          ("loop", "all_ready", "stitch"), ("loop", "some_failed", "failp")]
    for spec in scene_nodes:
        nid, typ = spec[0], spec[1]
        params = spec[2] if len(spec) > 2 else {}
        nodes.append(WorkflowNode(id=nid, type=typ, params=params, parent="loop"))
    E += scene_edges
    edges = [WorkflowEdge(id=f"e{i}", source=s, source_branch=b, target=t) for i, (s, b, t) in enumerate(E)]
    return Workflow(name="t", nodes=nodes, edges=edges)


def _render_wf(render_params=None):
    return _wf(
        [("vo", "voiceover"), ("spec", "spec_coder"), ("render", "render", render_params or {}),
         ("fix", "fixer"), ("acc", "accept_scene"), ("fails", "fail_scene")],
        [("vo", "next", "spec"), ("spec", "next", "render"),
         ("render", "ok", "acc"), ("render", "error", "fix"), ("render", "gave_up", "fails"),
         ("fix", "next", "render")],
    )


CTX = RunContext(project_id="p1", scene_id="s1")
SCENE_INIT = {"project_id": "p1", "scene_id": "s1", "scene_idx": 0, "title": "T", "narration": "N"}


def _run(graph, initial):
    return asyncio.run(graph.ainvoke(initial, config={"recursion_limit": RECURSION_LIMIT}))


def _recorder():
    records = []

    async def rec(r):
        records.append(r)

    return records, rec


# --- tests -----------------------------------------------------------------

def test_compiles_linear_scene_and_runs(reg):
    g = compile_scope(_render_wf(), "scene", CTX, registry=reg)
    out = _run(g, dict(SCENE_INIT))
    assert out["status"] == "ready"
    assert out["audio_path"] == "s1.wav"
    assert out["video_path"] == "render.mp4"
    assert out["visits"] == {"vo": 1, "spec": 1, "render": 1, "acc": 1}
    assert out["branches"] == {"vo": "next", "spec": "next", "render": "ok"}
    assert set(g.get_graph().nodes) >= {"vo", "spec", "render", "fix", "acc", "fails"}
    assert "topic" not in g.get_graph().nodes


def test_router_loop_until_gave_up(reg):
    g = compile_scope(_render_wf({"max_attempts": 2, "fail_until": 99}), "scene", CTX, registry=reg)
    out = _run(g, dict(SCENE_INIT))
    assert out["visits"]["render"] == 2
    assert out["visits"]["fix"] == 1
    assert out["visits"]["fails"] == 1
    assert "acc" not in out["visits"]
    assert out["branches"]["render"] == "gave_up"
    assert out["status"] == "failed"
    assert out["error"] == "boom 2"


def test_duplicate_node_types_count_visits_separately(reg):
    wf = _wf(
        [("r1", "render", {"fail_until": 1}), ("fix", "fixer"), ("r2", "render"),
         ("acc", "accept_scene"), ("fails", "fail_scene")],
        [("r1", "ok", "r2"), ("r1", "error", "fix"), ("r1", "gave_up", "fails"),
         ("fix", "next", "r1"),
         ("r2", "ok", "acc"), ("r2", "error", "fails"), ("r2", "gave_up", "fails")],
    )
    out = _run(compile_scope(wf, "scene", CTX, registry=reg), dict(SCENE_INIT))
    assert out["visits"] == {"r1": 2, "fix": 1, "r2": 1, "acc": 1}
    assert out["branches"] == {"r1": "ok", "fix": "next", "r2": "ok"}
    assert out["video_path"] == "r2.mp4"


def test_recorder_receives_running_then_done_with_branch(reg):
    records, rec = _recorder()
    g = compile_scope(_render_wf({"fail_until": 1}), "scene", CTX, recorder=rec, registry=reg)
    _run(g, dict(SCENE_INIT))
    seq = [(r.graph_node_id, r.visit, r.status, r.branch) for r in records]
    assert seq == [
        ("vo", 1, "running", None), ("vo", 1, "done", "next"),
        ("spec", 1, "running", None), ("spec", 1, "done", "next"),
        ("render", 1, "running", None), ("render", 1, "done", "error"),
        ("fix", 1, "running", None), ("fix", 1, "done", "next"),
        ("render", 2, "running", None), ("render", 2, "done", "ok"),
        ("acc", 1, "running", None), ("acc", 1, "done", None),
    ]
    assert all(r.project_id == "p1" and r.scene_id == "s1" for r in records)
    assert records[0].node_type == "voiceover"
    done = [r for r in records if r.status == "done"]
    assert all(r.finished_at is not None and r.finished_at >= r.started_at for r in done)
    assert done[2].summary == {"error": "boom 1"}
    assert done[3].summary == {"attempts": 1}
    # outside the media root: stored absolute (resolve_stored honours absolute paths)
    assert done[4].artifacts == {"video": str(Path("render.mp4").resolve())}
    assert done[4].summary == {}  # None values are dropped


def test_disabled_node_recorded_as_skipped(reg):
    records, rec = _recorder()
    wf = _render_wf()
    wf.node("vo").params = {"enabled": False}
    out = _run(compile_scope(wf, "scene", CTX, recorder=rec, registry=reg), dict(SCENE_INIT))
    vo_done = [r for r in records if r.graph_node_id == "vo" and r.status != "running"]
    # skipped whatever the update is (here the disabled node still returns muted=True)
    assert [(r.status, r.branch) for r in vo_done] == [("skipped", "next")]
    assert out["muted"] is True
    assert "audio_path" not in out
    assert [r.status for r in records if r.graph_node_id == "spec"] == ["running", "done"]


def test_enabled_node_recorded_as_done(reg):
    records, rec = _recorder()
    _run(compile_scope(_render_wf(), "scene", CTX, recorder=rec, registry=reg), dict(SCENE_INIT))
    assert [r.status for r in records if r.graph_node_id == "vo"] == ["running", "done"]


def test_exception_records_failed_and_reraises(reg):
    records, rec = _recorder()
    wf = _wf(
        [("boom", "explode"), ("acc", "accept_scene"), ("fails", "fail_scene"),
         ("r", "render")],
        [("boom", "next", "r"), ("r", "ok", "acc"), ("r", "error", "fails"), ("r", "gave_up", "fails")],
    )
    g = compile_scope(wf, "scene", CTX, recorder=rec, registry=reg)
    with pytest.raises(RuntimeError):
        _run(g, dict(SCENE_INIT))
    assert [r.status for r in records] == ["running", "failed"]
    assert records[1].summary == {"error": "x" * 2000}
    assert records[1].finished_at is not None


def test_cancelled_node_records_failed(reg):
    records, rec = _recorder()
    wf = _wf(
        [("wait", "hang"), ("acc", "accept_scene"), ("fails", "fail_scene"), ("r", "render")],
        [("wait", "next", "r"), ("r", "ok", "acc"), ("r", "error", "fails"), ("r", "gave_up", "fails")],
    )
    g = compile_scope(wf, "scene", CTX, recorder=rec, registry=reg)

    async def main():
        task = asyncio.create_task(g.ainvoke(dict(SCENE_INIT), config={"recursion_limit": RECURSION_LIMIT}))
        while not records:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())
    assert [(r.graph_node_id, r.status) for r in records] == [("wait", "running"), ("wait", "failed")]
    assert records[1].summary == {"error": "cancelled"}
    assert records[1].finished_at is not None


def test_recorder_requires_project_id(reg):
    _, rec = _recorder()
    with pytest.raises(ValueError):
        compile_scope(_render_wf(), "scene", RunContext(project_id=None), recorder=rec, registry=reg)
    compile_scope(_render_wf(), "scene", RunContext(project_id=None), registry=reg)  # fine without recorder


def test_settings_overlay_active_during_run(reg):
    wf = _wf(
        [("probe", "settings_probe", {"scenes": 7, "prompt": "custom"}), ("plain", "settings_probe"),
         ("acc", "accept_scene"), ("fails", "fail_scene"), ("r", "render")],
        [("probe", "next", "plain"), ("plain", "next", "r"),
         ("r", "ok", "acc"), ("r", "error", "fails"), ("r", "gave_up", "fails")],
    )
    g = compile_scope(wf, "scene", CTX, registry=reg)

    seen = {}

    async def main():
        out = await g.ainvoke(dict(SCENE_INIT), config={"recursion_limit": RECURSION_LIMIT})
        seen["after"] = get_settings().max_scenes
        return out

    base = get_settings().max_scenes
    out = asyncio.run(main())
    assert out["context"] == f"{base}|default"  # the second probe (no params) sees base values
    assert seen["after"] == base

    # Run only the configured probe to see its overlay.
    wf2 = _wf(
        [("probe", "settings_probe", {"scenes": 7, "prompt": "custom"}),
         ("acc", "accept_scene"), ("fails", "fail_scene"), ("r", "render")],
        [("probe", "next", "r"), ("r", "ok", "acc"), ("r", "error", "fails"), ("r", "gave_up", "fails")],
    )
    out2 = _run(compile_scope(wf2, "scene", CTX, registry=reg), dict(SCENE_INIT))
    assert out2["context"] == "7|custom"
    assert get_settings().max_scenes == base


def test_invalid_workflow_raises_workflow_invalid(reg):
    wf = _render_wf()
    wf.edges = [e for e in wf.edges if not (e.source == "render" and e.source_branch == "gave_up")]
    with pytest.raises(WorkflowInvalid) as ei:
        compile_scope(wf, "scene", CTX, registry=reg)
    assert any(i.code == "branch_unconnected" and i.node_id == "render" for i in ei.value.issues)


def test_studio_scope_stops_at_storyboard_gate(reg):
    records, rec = _recorder()
    ctx = RunContext(project_id="p1")
    g = compile_scope(_render_wf(), "studio", ctx, recorder=rec, registry=reg)
    assert set(g.get_graph().nodes) - {"__start__", "__end__"} == {"topic", "writer", "review"}
    out = _run(g, {"topic": "Fourier", "audience_level": "beginner", "project_id": "p1"})
    assert out["storyboard"] == {"scenes": ["Fourier"]}
    assert out["visits"] == {"topic": 1, "writer": 1, "review": 1}
    assert out["branches"]["review"] == "approved"
    review_done = [r for r in records if r.graph_node_id == "review" and r.status == "done"][0]
    assert review_done.summary == {"approved": True, "issues": []}
    assert review_done.scene_id is None
    # empty update from a node without an `enabled` param is plain "done"
    assert [r.status for r in records if r.graph_node_id == "topic"] == ["running", "done"]


def test_studio_revise_loop_reruns_director(reg):
    records, rec = _recorder()
    wf = _render_wf()
    wf.nodes.append(WorkflowNode(id="director", type="director"))
    wf.node("review").params = {"approve_on": 2}
    for e in wf.edges:
        if e.source == "writer":
            e.target = "director"
        if e.source == "review" and e.source_branch == "revise":
            e.target = "director"
    wf.edges.append(WorkflowEdge(id="ed", source="director", target="review"))
    g = compile_scope(wf, "studio", RunContext(project_id="p1"), recorder=rec, registry=reg)
    out = _run(g, {"topic": "Fourier", "audience_level": "beginner"})
    assert out["visits"] == {"topic": 1, "writer": 1, "director": 2, "review": 2}
    assert out["branches"]["review"] == "approved"
    assert out["storyboard"]["draft"] == 2
    assert [(r.graph_node_id, r.visit, r.branch) for r in records if r.status == "done"] == [
        ("topic", 1, "next"), ("writer", 1, "next"), ("director", 1, "next"),
        ("review", 1, "revise"), ("director", 2, "next"), ("review", 2, "approved"),
    ]
    assert records[7].summary == {"approved": False, "issues": ["too long"]}


def test_studio_scope_plain_edge_into_gate_maps_to_end(reg):
    wf = _render_wf()
    wf.nodes = [n for n in wf.nodes if n.id != "review"]
    wf.edges = [e for e in wf.edges if "review" not in (e.source, e.target)]
    wf.edges.append(WorkflowEdge(id="wg", source="writer", target="gate"))
    out = _run(compile_scope(wf, "studio", RunContext(project_id="p1"), registry=reg),
               {"topic": "x", "audience_level": "b"})
    assert out["visits"] == {"topic": 1, "writer": 1}
    assert out["branches"] == {"topic": "next", "writer": "next"}


def test_summary_keeps_inspector_evidence():
    from app.workflow.compiler import SUMMARY_KEYS

    for key in ("layout_defects", "qa_failures", "check_results"):
        assert key in SUMMARY_KEYS
