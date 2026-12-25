"""Exercise the layout gate with dry-run probe results in memory."""

import asyncio
from pathlib import Path

import pytest

from app.agents import scene_graph
from app.pipeline.geometry_probe import ObjBox, ProbeError, ProbeResult, Snapshot
from app.pipeline.spec_compiler import compile_spec
from app.schemas.spec import SceneSpecV2
from app.workflow.compiler import RunContext, compile_scope
from app.workflow.nodes import layout_check
from app.workflow.nodes.layout_check import LayoutCheckNode
from app.workflow.nodes.spec_coder import SpecCoderNode
from app.workflow.store import load_default_workflow
from app.workflow.types import NodeContext, WorkflowEdge, WorkflowNode


def _spec(object_id="panel"):
    return SceneSpecV2.model_validate({
        "title": "Layout example",
        "beats": [
            {"description": "Draw a panel", "actions": [
                {"op": "add_shape", "id": object_id, "shape": "rect", "width": 2, "height": 1},
            ]},
            {"description": "Draw a marker", "actions": [
                {"op": "remove", "target": object_id},
                {"op": "add_shape", "id": "marker", "shape": "dot"},
            ]},
            {"description": "Draw the end", "actions": [
                {"op": "remove", "target": "marker"},
                {"op": "add_shape", "id": "end", "shape": "circle"},
            ]},
        ],
    })


def _probe(*boxes):
    return ProbeResult(tagged=True, snapshots=[
        Snapshot(beat=0, t=1, objects=list(boxes)),
        Snapshot(beat=1, t=2, objects=[_panel("marker")]),
        Snapshot(beat=2, t=3, objects=[_panel("end")]),
    ])


def _panel(object_id="panel", *, x=0):
    return ObjBox(id=object_id, x0=x, x1=x + 2, y0=0, y1=1, stroke_opacity=1)


def _stub_probe(monkeypatch, result):
    async def fake(code, work_dir):
        work_dir.mkdir(parents=True, exist_ok=True)
        (work_dir / "probe.json").write_text(result.model_dump_json())
        return result

    monkeypatch.setattr(layout_check, "probe_scene", fake)


def _run(tmp_path, *, visit=1, state=None, max_attempts=4):
    node = LayoutCheckNode()
    ctx = NodeContext(graph_node_id="layout", visit=visit, workdir=tmp_path)
    params = node.resolve_params({"max_attempts": max_attempts})
    current = {"spec_json": _spec().dump_clean_json(), "code": "candidate", **(state or {})}
    update = asyncio.run(node.run(current, params, ctx))
    merged = {**current, **update}
    return update, node.choose_branch(merged, params, ctx), node.artifacts(merged, ctx)


def test_layout_check_ok_when_no_blocking(monkeypatch, tmp_path):
    _stub_probe(monkeypatch, _probe(_panel()))
    update, branch, artifacts = _run(tmp_path)
    assert branch == "ok"
    assert update["layout_defects"] == []
    assert update["best_layout_score"] == 0
    assert Path(artifacts["probe"]) == tmp_path / "runs/layout-1/probe.json"


def test_layout_check_defects_branch_carries_defects(monkeypatch, tmp_path):
    _stub_probe(monkeypatch, _probe(_panel(x=6)))
    update, branch, _ = _run(tmp_path)
    assert branch == "defects"
    (defect,) = update["layout_defects"]
    assert defect["check"] == "out_of_frame"
    assert defect["severity"] == "blocking"
    assert defect["object_ids"] == ["panel"]
    assert defect["suggestion"]["at"]
    assert update["best_layout_score"] == 10


def test_layout_check_gave_up_reverts_to_best(monkeypatch, tmp_path):
    _stub_probe(monkeypatch, _probe(_panel(x=6)))
    best, _, _ = _run(tmp_path)
    _stub_probe(monkeypatch, _probe())
    update, branch, _ = _run(
        tmp_path, visit=4, state={**best, "spec_json": _spec("missing").dump_clean_json(), "audio_duration": 8},
    )
    assert branch == "gave_up"
    assert update["spec_json"] == best["best_spec_json"]
    assert update["code"] == "candidate"
    assert update["layout_defects"] == [{**best["layout_defects"][0], "severity": "warning"}]
    assert best["best_layout_defects"][0]["severity"] == "blocking"
    assert "best_layout_score" not in update


def test_layout_check_probe_error_becomes_blocking_defect(monkeypatch, tmp_path):
    async def broken(code, work_dir):
        raise ProbeError("construct raised")

    monkeypatch.setattr(layout_check, "probe_scene", broken)
    update, branch, artifacts = _run(tmp_path)
    assert branch == "defects"
    (defect,) = update["layout_defects"]
    assert (defect["check"], defect["severity"], defect["detail"]) == (
        "coverage", "blocking", "probe failed: construct raised",
    )
    assert "probe" not in artifacts


def test_layout_check_summary_counts(monkeypatch, tmp_path):
    small_text = ObjBox(id="label", kind="text", x0=-2, x1=-1, y0=0, y1=1, font_size=16)
    _stub_probe(monkeypatch, _probe(_panel(x=6), small_text))
    update, _, _ = _run(tmp_path)
    assert (update["blocking"], update["warnings"]) == (1, 1)
    assert update["by_check"] == {"out_of_frame": 1, "text_size": 1}


@pytest.mark.parametrize("spec_path", [False, True])
def test_compiled_layout_check_preserves_selected_candidate(monkeypatch, tmp_path, spec_path):
    async def noop(state):
        return {}

    async def generate(self, state, params, ctx):
        return {"spec_json": _spec().dump_clean_json(), "code": "first", "spec_path": spec_path}

    async def revise(state):
        if state["visits"].get("layout"):
            return {"spec_json": _spec("missing").dump_clean_json(), "code": "second", "layout_defects": []}
        return {}

    async def render(state):
        return {"video_path": "stub.mp4", "error": None}

    async def probe(code, work_dir):
        assert spec_path, "raw fallback should bypass the spec layout gate"
        result = _probe(_panel(x=6)) if code == "first" else _probe()
        work_dir.mkdir(parents=True)
        (work_dir / "probe.json").write_text(result.model_dump_json())
        return result

    monkeypatch.setattr(layout_check, "probe_scene", probe)
    monkeypatch.setattr(SpecCoderNode, "run", generate)
    monkeypatch.setattr(scene_graph, "synth_tts", noop)
    monkeypatch.setattr(scene_graph, "mathcheck", revise)
    monkeypatch.setattr(scene_graph, "render_node", render)
    monkeypatch.setattr(scene_graph, "merge_node", noop)

    workflow = load_default_workflow()
    workflow.node("vision_qa").params = {"enabled": False}
    workflow.nodes.append(WorkflowNode(id="layout", type="layout_check", parent="for_each_scene",
                                       params={"max_attempts": 2}))
    (edge,) = workflow.out_edges("math_check")
    edge.target = "layout"
    workflow.edges.extend(
        WorkflowEdge(id=f"layout.{branch}", source="layout", source_branch=branch, target=target)
        for branch, target in (("ok", "render"), ("gave_up", "render"), ("defects", "math_check"))
    )
    records = []

    async def record(event):
        records.append(event)

    ctx = RunContext(project_id="project", scene_id="scene", workdir=tmp_path)
    graph = compile_scope(workflow, "scene", ctx, recorder=record)
    if not spec_path:
        prior_probe = tmp_path / "runs/layout-1/probe.json"
        prior_probe.parent.mkdir(parents=True)
        prior_probe.write_text("previous run")
    result = asyncio.run(graph.ainvoke({"narration": "A panel", "visual_description": "Show a panel"}))
    visits = [record for record in records if record.graph_node_id == "layout" and record.status == "done"]
    assert result["status"] == "ready"
    if spec_path:
        assert [visit.branch for visit in visits] == ["defects", "gave_up"]
        # gave_up reports the candidate it keeps (the best earlier spec), not this visit's probe.
        summary = {k: v for k, v in visits[1].summary.items() if k != "layout_defects"}
        assert summary == {"blocking": 1, "warnings": 0, "by_check": {"out_of_frame": 1}}
        assert visits[1].artifacts == {"probe": str(tmp_path / "runs/layout-1/probe.json")}
        assert result["code"] == "first"
        assert result["spec_json"] == _spec().dump_clean_json()
        assert result["layout_defects"] == [{**result["best_layout_defects"][0], "severity": "warning"}]
        assert result["layout_defects"][0]["object_ids"] == ["panel"]
    else:
        assert [visit.branch for visit in visits] == ["ok"]
        assert visits[0].artifacts == {}
        assert prior_probe.read_text() == "previous run"
        assert result["code"] == "first"
        assert result["layout_defects"] == []
        assert "best_layout_score" not in result


def test_layout_check_gave_up_summary_reports_selected_candidate(monkeypatch, tmp_path):
    _stub_probe(monkeypatch, _probe(_panel(x=6)))
    best, _, _ = _run(tmp_path)
    _stub_probe(monkeypatch, _probe(_panel(x=6), _panel("other", x=-8)))
    update, branch, _ = _run(tmp_path, visit=4, state={**best, "audio_duration": 8, "code": "second candidate"})
    assert branch == "gave_up"
    assert update["blocking"] == 1  # the reverted best candidate's count, not this visit's 2


def test_free_drawing_is_probed_with_named_objects_only_when_it_draws_the_same():
    spec = _spec()
    v1 = compile_spec(spec, 9, mode="v1")
    tagged = layout_check._tagged_v1(v1, spec, {"audio_duration": 9})
    assert "_tag(" in tagged and tagged == compile_spec(spec, 9, mode="v1_tags")
    edited = v1 + "        self.wait(1)\n"
    assert layout_check._tagged_v1(edited, spec, {"audio_duration": 9}) == edited
    assert layout_check._tagged_v1("v2 code", spec, {"spec_mode": "v2"}) == "v2 code"


def test_identical_layout_reuses_measurement_without_a_second_probe(monkeypatch, tmp_path):
    _stub_probe(monkeypatch, _probe(_panel(x=6)))
    best, _, _ = _run(tmp_path)

    async def unexpected_probe(*args, **kwargs):
        pytest.fail("an identical measured candidate should not be dry-run again")

    monkeypatch.setattr(layout_check, "probe_scene", unexpected_probe)
    update, branch, artifacts = _run(tmp_path, visit=4, state=best)

    assert branch == "gave_up"
    assert update["layout_probe_reused"] is True
    assert update["code"] == "candidate"
    assert update["blocking"] == 1
    assert artifacts == {"probe": str(tmp_path / "runs/layout-1/probe.json")}


def test_failed_probe_cannot_replace_a_measured_candidate(monkeypatch, tmp_path):
    _stub_probe(monkeypatch, _probe(_panel(x=6), _panel("other", x=-8)))
    best, _, _ = _run(tmp_path)

    async def broken(code, work_dir):
        raise ProbeError("timed out")

    monkeypatch.setattr(layout_check, "probe_scene", broken)
    update, branch, artifacts = _run(tmp_path, visit=4, state={**best, "code": "unmeasured"})
    assert branch == "gave_up"
    assert update["code"] == "candidate"
    assert update["blocking"] == 2
    assert artifacts == {"probe": str(tmp_path / "runs/layout-1/probe.json")}
