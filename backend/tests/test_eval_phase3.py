"""Phase 3 evaluation additions: layout metrics, scene pass, timeouts, summary."""
import asyncio
import csv
import importlib.util
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

OLD_COLUMNS = [
    "topic", "project_id", "scene_idx", "scene_status", "render_visits", "fixer_visits",
    "fallback_visits", "qa_visits", "qa_last_branch", "qa_issues", "seconds_total",
    "seconds_by_node", "final_video", "project_status", "error",
]
NEW_COLUMNS = [
    "scene_pass", "produced_video", "layout_checks", "spec_repairs", "vision_check_fails",
    "final_blocking_defects", "final_warnings", "final_layout_score",
    "safe_kit_visits", "spec_failed", "unlabelled_objects", "occupancy",
]

V1_SPEC = json.dumps({
    "title": "T",
    "beats": [{"description": "b", "actions": [
        {"op": "add_text", "id": "a", "text": "hi", "region": "top"},
        {"op": "add_shape", "id": "c", "shape": "circle", "region": "left"},
        {"op": "add_shape", "id": "d", "shape": "square", "region": "right"},
        {"op": "add_text", "id": "e", "text": "yo", "region": "bottom"},
    ]}],
})
V2_SPEC = json.dumps({
    "title": "T",
    "beats": [{"description": "b", "actions": [
        {"op": "add_shape", "id": "r", "shape": "rect", "width": 2, "height": 1},
    ]}],
})


def _run(coro):
    return asyncio.run(coro)


def _wf():
    from app.workflow.store import load_default_workflow
    return load_default_workflow()


@pytest.fixture
def env(isolated_storage, monkeypatch):
    from app.db.models import NodeRun
    from app.db.repositories import project_repo, scene_repo
    from app.db.session import make_session
    from app.services import production_service, storyboard_service

    state = {"scenes": [], "produce": None}

    def add_run(project_id, scene_id, node_type, visit, branch=None, run_id=None, t=0):
        t0 = datetime(2026, 1, 1) + timedelta(seconds=t)
        with make_session() as s:
            s.add(NodeRun(
                project_id=project_id, scene_id=scene_id, graph_node_id=node_type + "1",
                node_type=node_type, visit=visit, status="ok", branch=branch,
                started_at=t0, finished_at=t0 + timedelta(seconds=1), summary_json="{}",
                **({"run_id": run_id} if run_id else {}),
            ))
            s.commit()

    def fake_create_project(topic, audience_level, subject, workflow_id=None):
        return project_repo.create(topic=topic, audience_level=audience_level,
                                   subject=subject, status="drafting", workflow_id=workflow_id)

    async def fake_storyboard(project_id):
        for i, _ in enumerate(state["scenes"]):
            scene_repo.create(project_id=project_id, idx=i, title=f"s{i}", narration="n")

    async def fake_produce(project_id, *, scene_timeout):
        if state["produce"]:
            return await state["produce"](project_id)
        for sc, spec in zip(scene_repo.list_for_project(project_id), state["scenes"]):
            scene_repo.update(sc.id, status="ready", **spec)
        project_repo.update(project_id, status="ready")

    monkeypatch.setattr(storyboard_service, "create_project", fake_create_project)
    monkeypatch.setattr(storyboard_service, "generate_storyboard", fake_storyboard)
    state["real_produce"] = production_service.produce_project
    monkeypatch.setattr(production_service, "produce_project", fake_produce)
    state["add_run"] = add_run
    state["root"] = isolated_storage
    return state


def _read(path):
    with Path(path).open(newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)


def _patch_probe(monkeypatch, calls, defects=()):
    from app.pipeline.geometry_probe import ProbeResult
    from app.workflow import evaluate as ev

    async def fake_probe(code, work_dir, timeout_s=60):
        calls.append({"code": code, "work_dir": Path(work_dir)})
        return ProbeResult(snapshots=[], tagged=False)

    def fake_check(probe, relations, *, check_unlabelled):
        assert check_unlabelled is True
        calls[-1]["relations"] = relations
        return list(defects)

    monkeypatch.setattr(ev, "probe_scene", fake_probe)
    monkeypatch.setattr(ev, "check_layout", fake_check)


def test_new_columns_appended_in_order(env, monkeypatch):
    from app.workflow.evaluate import COLUMNS, evaluate

    _patch_probe(monkeypatch, [])
    env["scenes"] = [{"manim_code": "x = 1"}]
    out = env["root"] / "o.csv"
    _run(evaluate(_wf(), ["t"], out))
    names, rows = _read(out)
    assert COLUMNS == OLD_COLUMNS + NEW_COLUMNS
    assert names == COLUMNS
    assert rows[0]["scene_pass"] == "true" and rows[0]["produced_video"] == "true"


def test_scene_pass_false_when_any_gave_up(env, monkeypatch):
    from app.db.repositories import scene_repo
    from app.workflow.evaluate import evaluate

    _patch_probe(monkeypatch, [])

    async def produce(pid):
        s0, s1 = scene_repo.list_for_project(pid)
        for s in (s0, s1):
            scene_repo.update(s.id, status="ready", manim_code="x = 1")
        env["add_run"](pid, s0.id, "vision_checks", 1, branch="gave_up")
        env["add_run"](pid, s0.id, "vision_checks", 2, branch="fail", t=1)
        env["add_run"](pid, s0.id, "layout_check", 1, t=2)
        env["add_run"](pid, s0.id, "layout_check", 2, t=3)
        env["add_run"](pid, s0.id, "spec_repair", 1, t=4)
        env["add_run"](pid, s1.id, "vision_checks", 1, branch="pass")

    env["produce"] = produce
    env["scenes"] = [{}, {}]
    out = env["root"] / "o.csv"
    _run(evaluate(_wf(), ["t"], out))
    _, rows = _read(out)
    assert rows[0]["scene_pass"] == "false" and rows[0]["produced_video"] == "true"
    assert (rows[0]["layout_checks"], rows[0]["spec_repairs"], rows[0]["vision_check_fails"]) == ("2", "1", "2")
    assert rows[1]["scene_pass"] == "true"
    assert rows[1]["vision_check_fails"] == "0"


def test_counts_only_latest_run_id(env, monkeypatch):
    from app.db.repositories import scene_repo
    from app.workflow.evaluate import evaluate

    _patch_probe(monkeypatch, [])

    async def produce(pid):
        (s0,) = scene_repo.list_for_project(pid)
        scene_repo.update(s0.id, status="ready", manim_code="x = 1")
        env["add_run"](pid, s0.id, "vision_checks", 1, branch="gave_up", run_id="r1", t=0)
        env["add_run"](pid, s0.id, "layout_check", 1, run_id="r1", t=1)
        env["add_run"](pid, s0.id, "layout_check", 1, run_id="r2", t=10)

    env["produce"] = produce
    env["scenes"] = [{}]
    out = env["root"] / "o.csv"
    _run(evaluate(_wf(), ["t"], out))
    _, rows = _read(out)
    assert rows[0]["scene_pass"] == "true"
    assert rows[0]["layout_checks"] == "1" and rows[0]["vision_check_fails"] == "0"


def test_offline_probe_uses_v1_tags_for_v1_specs(env, monkeypatch):
    from app.pipeline.layout_checks import Defect
    from app.workflow import evaluate as ev

    calls, modes = [], []
    real = ev.compile_spec

    def spy(spec, target_duration=None, mode="v1"):
        modes.append((mode, target_duration))
        return real(spec, target_duration, mode=mode)

    monkeypatch.setattr(ev, "compile_spec", spy)
    defects = [
        Defect(check="overlap", severity="blocking", object_ids=["a"], detail="d"),
        Defect(check="clearance", severity="warning", object_ids=["a"], detail="d"),
        Defect(check="clearance", severity="warning", object_ids=["a"], detail="d"),
    ]
    _patch_probe(monkeypatch, calls, defects)
    env["scenes"] = [{"spec_json": V1_SPEC, "manim_code": "STORED", "duration_s": 12.5}]
    out = env["root"] / "o.csv"
    _run(ev.evaluate(_wf(), ["t"], out))
    assert modes == [("v1_tags", 12.5)]
    assert calls[0]["code"] != "STORED" and "VideoScene" in calls[0]["code"]
    assert calls[0]["work_dir"].name == "eval-probe"
    _, rows = _read(out)
    assert (rows[0]["final_blocking_defects"], rows[0]["final_warnings"], rows[0]["final_layout_score"]) == ("1", "2", "12")


def test_offline_probe_stored_code_for_v2_specs(env, monkeypatch):
    from app.workflow import evaluate as ev

    calls = []
    _patch_probe(monkeypatch, calls)
    env["scenes"] = [{"spec_json": V2_SPEC, "manim_code": "STORED_V2"}]
    _run(ev.evaluate(_wf(), ["t"], env["root"] / "o.csv"))
    assert calls[0]["code"] == "STORED_V2"
    assert calls[0]["relations"].label_target == {}


def test_offline_probe_untagged_for_raw_code(env, monkeypatch):
    from app.pipeline.layout_checks import Relations
    from app.workflow import evaluate as ev

    calls = []
    _patch_probe(monkeypatch, calls)
    env["scenes"] = [{"manim_code": "RAW"}]
    out = env["root"] / "o.csv"
    _run(ev.evaluate(_wf(), ["t"], out))
    assert calls[0]["code"] == "RAW"
    assert calls[0]["relations"] == Relations()
    _, rows = _read(out)
    assert rows[0]["final_blocking_defects"] == "0" and rows[0]["final_layout_score"] == "0"


def test_probe_error_blanks_final_columns(env, monkeypatch):
    from app.pipeline.geometry_probe import ProbeError
    from app.workflow import evaluate as ev

    async def boom(code, work_dir, timeout_s=60):
        raise ProbeError("no output")

    monkeypatch.setattr(ev, "probe_scene", boom)
    env["scenes"] = [{"manim_code": "RAW"}]
    out = env["root"] / "o.csv"
    _run(ev.evaluate(_wf(), ["t"], out))
    _, rows = _read(out)
    assert rows[0]["final_blocking_defects"] == "" and rows[0]["final_layout_score"] == ""
    assert "no output" in rows[0]["error"]


def test_scene_timeout_marks_failed(env, monkeypatch):
    from app.db.repositories import project_repo, scene_repo
    from app.services import production_service
    from app.workflow.evaluate import evaluate

    _patch_probe(monkeypatch, [])

    async def produce(scene, **kwargs):
        if scene.idx == 0:
            scene_repo.update(scene.id, status="ready", manim_code="x = 1")
            return True
        await asyncio.sleep(30)

    monkeypatch.setattr(production_service, "_wait_for_storyboard", _list_scenes)
    monkeypatch.setattr(production_service, "produce_project", env["real_produce"])
    monkeypatch.setattr(production_service, "produce_scene", produce)
    env["scenes"] = [{}, {}]
    out = env["root"] / "o.csv"
    _run(evaluate(_wf(), ["slow", "slow2"], out, scene_timeout=0.05))
    _, rows = _read(out)
    assert len(rows) == 4  # continued with the second topic
    r0, r1 = rows[0], rows[1]
    assert r0["scene_status"] == "ready" and r1["scene_status"] == "failed"
    assert r1["error"] == "scene timeout" or "scene timeout" in r1["error"]
    assert r1["scene_pass"] == "false" and r1["produced_video"] == "false"
    assert r0["project_status"] == "failed"
    assert project_repo.list()[0].status == "failed"
    assert scene_repo.list_for_project(project_repo.list()[0].id)[1].error == "scene timeout"


async def _list_scenes(project_id):
    from app.db.repositories import scene_repo

    return scene_repo.list_for_project(project_id)


def test_cli_scene_timeout_flag():
    from app.workflow.evaluate import parse_args

    assert parse_args(["--workflow", "d", "--topics", "t"]).scene_timeout == 900
    assert parse_args(["--workflow", "d", "--topics", "t", "--scene-timeout", "5"]).scene_timeout == 5


def test_topics_file():
    p = Path(__file__).resolve().parents[1] / "scripts" / "topics_eval10.txt"
    lines = p.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10 and lines[0] == "Why does a boat float on water"
    assert lines[-1] == "What happens in a chemical equilibrium"


def test_eval_summary_table(tmp_path, capsys):
    path = Path(__file__).resolve().parents[1] / "scripts" / "eval_summary.py"
    spec = importlib.util.spec_from_file_location("eval_summary", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    from app.workflow.evaluate import COLUMNS

    def row(topic, **kw):
        base = {c: "" for c in COLUMNS} | {"topic": topic, "scene_idx": "0"}
        return base | kw

    csv_path = tmp_path / "a.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerow(row("A", scene_pass="true", produced_video="true", render_visits="2",
                       final_blocking_defects="1", final_warnings="2", vision_check_fails="0",
                       seconds_total="10"))
        w.writerow(row("A", scene_pass="false", produced_video="true", render_visits="4",
                       final_blocking_defects="3", final_warnings="0", vision_check_fails="2",
                       seconds_total="20"))
        w.writerow(row("B", scene_pass="false", produced_video="false", render_visits="0",
                       final_blocking_defects="", final_warnings="", vision_check_fails="0",
                       seconds_total="30"))
    assert mod.main(["--label", "Default", str(csv_path)]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out[0].startswith("| Workflow | Topics | Scenes | Scene pass rate")
    assert set(out[1].replace("|", "").replace("-", "").replace(" ", "").replace(":", "")) == set()
    cells = [c.strip() for c in out[2].strip("|").split("|")]
    assert cells[:3] == ["Default", "2", "3"]
    assert cells[3] == "33%" and cells[4] == "67%"
    assert cells[5] == "2.00" and cells[6] == "2.00" and cells[7] == "1.00"
    assert cells[8] == "0.67" and cells[9] == "20.0"


def test_offline_probe_stored_code_when_already_tagged(env, monkeypatch):
    """A Quality v2 scene compiled in v2 mode is probed as rendered, even with v1-only vocabulary."""
    from app.workflow import evaluate as ev

    calls = []
    _patch_probe(monkeypatch, calls)
    env["scenes"] = [{"spec_json": V1_SPEC, "manim_code": "def _tag(m, i, k):\n    return m\nSTORED_TAGGED"}]
    _run(ev.evaluate(_wf(), ["t"], env["root"] / "o.csv"))
    assert calls[0]["code"].endswith("STORED_TAGGED")


def test_evaluation_reports_labels_without_changing_geometric_score(env, monkeypatch):
    from app.pipeline.geometry_probe import ObjBox, ProbeResult, Snapshot
    from app.workflow import evaluate as ev

    async def fake_probe(*args, **kwargs):
        return ProbeResult(tagged=False, snapshots=[Snapshot(beat=0, t=1.0, objects=[
            ObjBox(id="m0", inferred_kind="shape", x0=-1, x1=1, y0=-1, y1=1, fill_opacity=1),
        ])])

    monkeypatch.setattr(ev, "probe_scene", fake_probe)
    env["scenes"] = [{"manim_code": "RAW"}]
    out = env["root"] / "o.csv"
    _run(ev.evaluate(_wf(), ["t"], out))
    _, rows = _read(out)
    assert rows[0]["unlabelled_objects"] == "1"
    assert rows[0]["final_blocking_defects"] == "0"
    assert len(json.loads(rows[0]["occupancy"])) == 12


def test_occupancy_grid_counts_union_and_ignores_group_bounds():
    from app.pipeline.geometry_probe import ObjBox, Snapshot
    from app.pipeline.layout_checks import SAFE_X0, SAFE_X1, SAFE_Y0, SAFE_Y1, occupancy_grid

    box = ObjBox(id="box", x0=SAFE_X0, x1=SAFE_X1, y0=SAFE_Y0, y1=SAFE_Y1)
    group = box.model_copy(update={"id": "group", "kind": "group"})
    assert occupancy_grid(Snapshot(beat=0, t=0, objects=[group])) == [0.0] * 12
    assert occupancy_grid(Snapshot(beat=0, t=0, objects=[box, box, group])) == [1.0] * 12
