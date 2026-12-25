"""Built-in graph persistence, evaluation CLI lookup, and compiled scene routing."""

import asyncio
import hashlib
import json

import pytest

from app.agents import scene_graph, vision_critic
from app.config import get_settings
from app.db.repositories import workflow_repo
from app.pipeline.geometry_probe import ObjBox, ProbeResult, Snapshot
from app.pipeline.spec_compiler import compile_spec
from app.prompts.spec_repair import SpecRepair
from app.schemas.spec import SceneSpecV2
from app.workflow import evaluate, store
from app.workflow.compiler import RunContext, compile_scope
from app.workflow.nodes import layout_check, spec_coder_kits, spec_repair
from app.workflow.types import Workflow
from app.workflow.validator import validate_workflow


# SHA-256 of the committed version 1 Default JSON before the Phase 3 additions.
DEFAULT_V1_SHA256 = "095e5245f200a131f5af934ec13f4e9926622f99a69e0d4c7777f7067d5dbc29"


def _builtin(filename):
    return Workflow.model_validate_json((store.BUILTIN_DIR / filename).read_text(encoding="utf-8"))


def _assert_shared_studio(workflow):
    default = store.load_default_workflow()
    outer = [node for node in default.nodes if node.parent is None]
    assert [node for node in workflow.nodes if node.parent is None] == outer
    outer_ids = {node.id for node in outer}
    assert [edge for edge in workflow.edges if edge.source in outer_ids and edge.target in outer_ids] == [
        edge for edge in default.edges if edge.source in outer_ids and edge.target in outer_ids
    ]


def test_quality_v2_validates():
    workflow = _builtin("quality_v2.json")
    assert (workflow.name, workflow.version) == ("Quality v2", 2)
    assert validate_workflow(workflow) == []
    _assert_shared_studio(workflow)


def test_direct_code_validates():
    workflow = _builtin("direct_code.json")
    assert (workflow.name, workflow.version) == ("Direct code", 1)
    assert validate_workflow(workflow) == []
    _assert_shared_studio(workflow)


def test_sync_inserts_all_builtins_default_unchanged(isolated_storage):
    from app.db.session import init_db
    from app.main import startup

    init_db()
    original = store.sync_builtin_default()
    default_json = store.BUILTIN_DEFAULT_PATH.read_text(encoding="utf-8")
    assert hashlib.sha256(default_json.encode("utf-8")).hexdigest() == DEFAULT_V1_SHA256

    startup()
    first = {row.name: row for row in workflow_repo.list()}
    expected = {
        "Default": store.load_default_workflow(),
        "Quality v2": _builtin("quality_v2.json"),
        "Direct code": _builtin("direct_code.json"),
        "Kits": _builtin("kits.json"),
        "Smart": _builtin("smart.json"),
        "Solve question": _builtin("question.json"),
    }
    assert set(first) == set(expected)
    for name, row in first.items():
        assert row.builtin and row.builtin_version == expected[name].version
        assert row.is_default is (name == "Default")
        assert Workflow.model_validate_json(row.graph_json) == expected[name]

    assert workflow_repo.get_default().id == original.id
    assert first["Default"].graph_json == original.graph_json
    assert first["Default"].updated_at == original.updated_at

    synced = store.sync_builtin_workflows()
    assert {row.name: row.id for row in synced} == {name: row.id for name, row in first.items()}
    assert {row.name: (row.id, row.updated_at) for row in workflow_repo.list()} == {
        name: (row.id, row.updated_at) for name, row in first.items()
    }


@pytest.mark.parametrize("name", ["Quality v2", "Direct code", "Kits"])
def test_evaluate_accepts_builtin_name(isolated_storage, monkeypatch, name):
    topics = isolated_storage / "topics.txt"
    topics.write_text("Why boats float\n", encoding="utf-8")
    output = isolated_storage / "eval.csv"
    captured = {}

    async def fake_evaluate(workflow, topics, out, audience, *, workflow_id, scene_timeout):
        captured.update(workflow=workflow, workflow_id=workflow_id, topics=topics, out=out)
        return out

    monkeypatch.setattr(evaluate, "evaluate", fake_evaluate)
    assert evaluate.main(["--workflow", name, "--topics", str(topics), "--out", str(output)]) == 0

    row = workflow_repo.get_builtin(name)
    assert captured == {
        "workflow": Workflow.model_validate_json(row.graph_json), "workflow_id": row.id,
        "topics": ["Why boats float"], "out": output,
    }
    assert workflow_repo.get_default().name == "Default"


def _spec():
    return SceneSpecV2.model_validate({
        "title": "Why boats float",
        "beats": [{"description": "Boats and water", "actions": [
            {"op": "add_shape", "id": "water", "shape": "rect", "width": 4, "height": 2,
             "fill": "blue", "at": [-3, 0]},
            {"op": "add_shape", "id": "hull", "shape": "triangle", "color": "orange", "at": [5, 0]},
            {"op": "add_text", "id": "caption", "text": "Buoyancy", "at": [0, -2]},
        ]}],
    })


def _stub_scene_io(monkeypatch, tmp_path, *, layout_blocks=False, vision_fails=False, render_failures=0):
    spec = _spec()
    render_file = tmp_path / "animation.mp4"
    final_file = tmp_path / "scene_final.mp4"
    probe_calls = render_calls = vision_calls = 0
    repair_prompts = []

    async def voiceover(state):
        return {"audio_path": None, "audio_duration": 8.0, "muted": True}

    async def generate_spec_with(state, schema, prompt, mode, **kwargs):
        assert (schema, mode) == (SceneSpecV2, "v2")
        return {"spec_json": spec.dump_clean_json(), "code": compile_spec(spec, 8.0, mode=mode)}

    async def generate_kits(self, state, params, ctx):
        update = await scene_graph.generate_spec_with(state, SceneSpecV2, "", "v2")
        return {**update, "spec_mode": "v2", "spec_path": not update.get("spec_failed")}

    async def mathcheck(state):
        return {}

    async def probe_scene(code, work_dir):
        nonlocal probe_calls
        probe_calls += 1
        hull_left = 6.5 if layout_blocks and probe_calls == 1 else 4
        return ProbeResult(tagged=True, snapshots=[Snapshot(beat=0, t=1, objects=[
            ObjBox(id="water", x0=-5, x1=-1, y0=-0.5, y1=1.5, fill_opacity=1),
            ObjBox(id="hull", x0=hull_left, x1=hull_left + 1, y0=0, y1=1, stroke_opacity=1),
            # Keep this warning so render and vision repairs must use their fresh evidence.
            ObjBox(id="caption", kind="text", x0=-0.5, x1=0.5, y0=-2, y1=-1.5,
                   font_size=16, fill_opacity=1),
        ])])

    async def repair_call(llm, messages, schema, **kwargs):
        assert schema is SpecRepair
        repair_prompts.append(messages[1][1])
        revised = spec.model_copy(deep=True)
        if layout_blocks:
            hull = next(action for beat in revised.beats for action in beat.actions if action.id == "hull")
            hull.at = [4.5, 0.5]
        return SpecRepair(spec=revised, changes=[], preserve=["water", "hull", "caption"])

    async def render(state):
        nonlocal render_calls
        render_calls += 1
        if render_calls <= render_failures:
            return {"video_path": None, "error": f"render failed {render_calls}"}
        render_file.write_bytes(b"stub animation")
        return {"video_path": str(render_file), "error": None}

    async def merge(state):
        final_file.write_bytes(b"stub animation with captions")
        return {"video_path": str(final_file), "duration_s": 8.0}

    async def check_items(video_path, items, frames_dir=None):
        nonlocal vision_calls
        vision_calls += 1
        verdict = "fail" if vision_fails and vision_calls == 1 else "pass"
        return vision_critic.ChecksVerdict(results=[
            vision_critic.ItemResult(item_id=item.id, verdict=verdict, evidence="stub evidence")
            for item in items
        ])

    async def codegen(state):
        return {"code": "raw animation", "spec_json": None}

    async def fallback_codegen(state):
        return {**await codegen(state), "fell_back": True}

    async def fix_code(state):
        return {"code": "fixed animation", "spec_json": None}

    async def critique_scene(*args, **kwargs):
        return vision_critic.VisualVerdict(passed=True, issues=[])

    monkeypatch.setenv("ANIMIND_TTS_ENABLED", "true")
    monkeypatch.setenv("ANIMIND_VISION_CRITIQUE", "true")
    get_settings.cache_clear()
    for name, stub in {
        "synth_tts": voiceover, "generate_spec_with": generate_spec_with, "mathcheck": mathcheck,
        "render_node": render, "merge_node": merge, "fallback_codegen": fallback_codegen,
        "generate_code": codegen, "fix_code": fix_code,
    }.items():
        monkeypatch.setattr(scene_graph, name, stub)
    monkeypatch.setattr(spec_coder_kits.SpecCoderKitsNode, "run", generate_kits)
    monkeypatch.setattr(layout_check, "probe_scene", probe_scene)
    monkeypatch.setattr(spec_repair, "planner_llm", lambda: None)
    monkeypatch.setattr(spec_repair, "structured_call", repair_call)
    monkeypatch.setattr(vision_critic, "check_items", check_items)
    monkeypatch.setattr(vision_critic, "critique_scene", critique_scene)
    return repair_prompts


def _compile_and_run(tmp_path, filename, *, status="ready", **initial):
    completed = []

    async def record(visit):
        if visit.status == "done":
            if visit.graph_node_id == "layout_check":
                assert visit.summary["by_check"]["text_size"] == 1
            completed.append((visit.graph_node_id, visit.branch))

    ctx = RunContext(project_id="project", scene_id="scene", workdir=tmp_path)
    graph = compile_scope(_builtin(filename), "scene", ctx, recorder=record)
    result = asyncio.run(graph.ainvoke({
        "project_id": ctx.project_id, "scene_id": ctx.scene_id, "attempts": 1,
        "narration": "The boat floats.", "visual_description": "Show a hull above the water.",
        **initial,
    }))
    assert result["status"] == status
    return result, completed


QUALITY_ENTRY = [("voiceover", "next"), ("spec_coder_v2", "next"), ("math_check", "next")]
QUALITY_ACCEPT = [("merge", "ok"), ("vision_checks", "pass"), ("accept_scene", None)]


def test_quality_v2_layout_defect_route(isolated_storage, monkeypatch):
    prompts = _stub_scene_io(monkeypatch, isolated_storage, layout_blocks=True)
    result, visits = _compile_and_run(isolated_storage, "quality_v2.json")
    assert visits == QUALITY_ENTRY + [
        ("layout_check", "defects"), ("spec_repair", "recheck"), ("layout_check", "ok"), ("render", "ok"),
    ] + QUALITY_ACCEPT
    assert result["repair_trigger"] == "layout"
    assert len(prompts) == 1 and '"out_of_frame"' in prompts[0]


def test_quality_v2_vision_fail_route(isolated_storage, monkeypatch):
    prompts = _stub_scene_io(monkeypatch, isolated_storage, vision_fails=True)
    result, visits = _compile_and_run(isolated_storage, "quality_v2.json")
    assert visits == QUALITY_ENTRY + [
        ("layout_check", "ok"), ("render", "ok"), ("merge", "ok"), ("vision_checks", "fail"),
        ("spec_repair", "recheck"), ("layout_check", "ok"), ("render", "ok"),
    ] + QUALITY_ACCEPT
    assert result["repair_trigger"] == "vision"
    assert len(prompts) == 1 and "stub evidence" in prompts[0]
    assert '"text_size"' not in prompts[0]


def test_quality_v2_second_render_error_goes_fallback(isolated_storage, monkeypatch):
    prompts = _stub_scene_io(monkeypatch, isolated_storage, render_failures=2)
    result, visits = _compile_and_run(isolated_storage, "quality_v2.json")
    assert visits == QUALITY_ENTRY + [
        ("layout_check", "ok"), ("render", "error_spec"), ("spec_repair", "recheck"),
        ("layout_check", "ok"), ("render", "error_spec"), ("spec_repair", "fallback"),
        ("fallback_coder", "next"), ("render", "ok"),
    ] + QUALITY_ACCEPT
    assert result["repair_trigger"] == "render"
    assert result["render_spec_repairs"] == 1
    assert result["fell_back"] is True and result["spec_json"] is None
    assert result["code"] == "raw animation"
    assert len(prompts) == 1 and "render failed 1" in prompts[0]
    assert '"text_size"' not in prompts[0]


def test_direct_code_render_error_routes_to_fixer(isolated_storage, monkeypatch):
    prompts = _stub_scene_io(monkeypatch, isolated_storage, render_failures=1)
    result, visits = _compile_and_run(isolated_storage, "direct_code.json")
    assert visits == [
        ("voiceover", "next"), ("raw_coder", "next"), ("render", "error"), ("fixer", "next"),
        ("render", "ok"), ("merge", "ok"), ("vision_qa", "pass"), ("accept_scene", None),
    ]
    assert result["code"] == "fixed animation"
    assert not prompts


def test_kits_validates():
    workflow = _builtin("kits.json")
    assert workflow.name == "Kits"
    assert validate_workflow(workflow) == []
    _assert_shared_studio(workflow)


def test_kits_happy_route(isolated_storage, monkeypatch):
    _stub_scene_io(monkeypatch, isolated_storage)
    result, visits = _compile_and_run(isolated_storage, "kits.json")
    assert visits == [
        ("voiceover", "next"), ("spec_coder_kits", "next"), ("math_check", "next"),
        ("layout_check", "ok"), ("render", "ok"),
    ] + QUALITY_ACCEPT
    assert not result.get("fell_back")


@pytest.mark.parametrize("render_failures", [0, 1])
def test_kits_spec_failure_uses_safe_kit_once(isolated_storage, monkeypatch, render_failures):
    _stub_scene_io(monkeypatch, isolated_storage, render_failures=render_failures)

    async def spec_failure(*args, **kwargs):
        return {"spec_failed": True}

    monkeypatch.setattr(scene_graph, "generate_spec_with", spec_failure)
    result, visits = _compile_and_run(
        isolated_storage, "kits.json", status="failed" if render_failures else "ready",
    )
    assert visits[:3] == [("voiceover", "next"), ("spec_coder_kits", "failed"), ("safe_kit", "next")]
    assert result["fell_back"] is True
    if render_failures:
        assert visits[-3:] == [("render", "error"), ("safe_kit", "failed"), ("fail_scene", None)]
    else:
        assert visits[-3:] == QUALITY_ACCEPT


# ---------------------------------------------------------------- Smart

SMART_FREE = [("free_coder", "next"), ("free_math_check", "next"), ("free_layout", "ok"),
              ("free_render", "ok"), ("free_merge", "ok")]


def _free_drawing(monkeypatch, *, critique_passes=True):
    async def choose_custom(self, state, params, ctx):
        assert params["allow_custom"] is True
        return {"kit_custom": True, "spec_failed": False}

    async def generate_spec(state):
        return {"code": "free drawing", "spec_json": None, "spec_path": True}

    async def critique_scene(*args, **kwargs):
        return vision_critic.VisualVerdict(passed=critique_passes, issues=[] if critique_passes else ["text overlaps"])

    monkeypatch.setattr(spec_coder_kits.SpecCoderKitsNode, "run", choose_custom)
    monkeypatch.setattr(scene_graph, "generate_spec", generate_spec)
    monkeypatch.setattr(vision_critic, "critique_scene", critique_scene)


def test_smart_validates():
    workflow = _builtin("smart.json")
    assert workflow.name == "Smart"
    assert validate_workflow(workflow) == []
    _assert_shared_studio(workflow)


def test_smart_uses_the_kit_path_when_a_kit_fits(isolated_storage, monkeypatch):
    _stub_scene_io(monkeypatch, isolated_storage)
    result, visits = _compile_and_run(isolated_storage, "smart.json")
    assert visits == [
        ("voiceover", "next"), ("spec_coder_kits", "next"), ("math_check", "next"),
        ("layout_check", "ok"), ("render", "ok"),
    ] + QUALITY_ACCEPT


def test_smart_draws_freely_when_no_kit_fits(isolated_storage, monkeypatch):
    _stub_scene_io(monkeypatch, isolated_storage)
    _free_drawing(monkeypatch)
    result, visits = _compile_and_run(isolated_storage, "smart.json")
    assert visits == [("voiceover", "next"), ("spec_coder_kits", "custom")] + SMART_FREE + [
        ("free_vision", "pass"), ("accept_scene", None)]
    assert result["code"] == "free drawing"


def test_smart_repairs_an_overlap_in_free_drawing_before_rendering(isolated_storage, monkeypatch):
    from app.pipeline.layout_checks import Defect
    from app.workflow.nodes import layout_check, spec_repair

    _stub_scene_io(monkeypatch, isolated_storage)
    _free_drawing(monkeypatch)
    probed, measured = [], iter([
        [Defect(check="overlap", severity="blocking", object_ids=["a", "b"], detail="a and b overlap")], []])

    async def generate_spec(state):
        spec = {"title": "Hull", "beats": [{"description": "Draw", "actions": [
            {"op": "add_shape", "id": "a", "shape": "rect"}, {"op": "add_shape", "id": "b", "shape": "dot"}]}]}
        return {"code": "free drawing\n", "spec_json": json.dumps(spec), "spec_path": True}

    async def measure(code, spec, ctx, **options):
        probed.append(code)
        return next(measured)

    async def repair(self, state, params, ctx):
        assert state["layout_defects"][0]["object_ids"] == ["a", "b"]
        return {"spec_path": True, "spec_json": state["spec_json"], "code": "repaired drawing"}

    monkeypatch.setattr(scene_graph, "generate_spec", generate_spec)
    monkeypatch.setattr(layout_check, "_measure", measure)
    # The tagged compile matches the scene's code once its tag lines are removed.
    monkeypatch.setattr(layout_check, "compile_spec",
                        lambda spec, duration, mode: "free drawing" + "\n_tag(m, 'a', 'shape')\n" * (mode == "v1_tags"))
    monkeypatch.setattr(spec_repair.SpecRepairNode, "run", repair)
    result, visits = _compile_and_run(isolated_storage, "smart.json")
    assert ("free_layout", "defects") in visits and ("free_repair", "recheck") in visits
    assert visits.index(("free_layout", "ok")) < visits.index(("free_render", "ok"))
    # Free drawing is probed through tagged v1 code so a defect names its objects.
    assert probed[0] == "free drawing\n_tag(m, 'a', 'shape')\n"
    assert result["code"] == "repaired drawing"


def test_smart_keeps_its_best_take_when_visual_qa_never_passes(isolated_storage, monkeypatch):
    _stub_scene_io(monkeypatch, isolated_storage)
    _free_drawing(monkeypatch, critique_passes=False)
    result, visits = _compile_and_run(isolated_storage, "smart.json")
    # The fixer gets its attempts, then the scene is kept with a warning instead
    # of failing the whole video.
    assert visits[-2:] == [("free_vision", "gave_up"), ("accept_scene", None)]
    assert result["status"] == "ready"
    assert "text overlaps" in result["qa_warning"]


def test_smart_draws_a_failed_kit_scene_freely_instead_of_bullets(isolated_storage, monkeypatch):
    _stub_scene_io(monkeypatch, isolated_storage)

    async def kit_failure(self, state, params, ctx):
        return {"spec_failed": True, "spec_mode": "v2", "layout_defects": [{"stale": True}]}

    async def generate_spec(state):
        assert state["spec_mode"] == "v1" and state["layout_defects"] == []
        return {"code": "free drawing", "spec_json": None, "spec_path": True}

    monkeypatch.setattr(spec_coder_kits.SpecCoderKitsNode, "run", kit_failure)
    monkeypatch.setattr(scene_graph, "generate_spec", generate_spec)
    monkeypatch.setattr(vision_critic, "critique_scene",
                        lambda *a, **k: _passing_verdict())
    result, visits = _compile_and_run(isolated_storage, "smart.json")
    assert visits[:3] == [("voiceover", "next"), ("spec_coder_kits", "failed"), ("free_first", "free")]
    assert ("safe_kit", "next") not in visits
    assert result["code"] == "free drawing" and not result.get("safe_kit")


async def _passing_verdict():
    return vision_critic.VisualVerdict(passed=True, issues=[])


def test_free_drawing_first_hands_a_second_failure_to_the_safe_kit():
    import asyncio

    from app.workflow.nodes.free_drawing_first import FreeDrawingFirstNode

    node = FreeDrawingFirstNode()
    first = asyncio.run(node.run({}, {}, None))
    assert node.choose_branch(first, {}, None) == "free"
    for state in ({"free_tried": True}, {"safe_kit": True}):
        assert node.choose_branch(asyncio.run(node.run(state, {}, None)), {}, None) == "safe"


INCLINE_DRAFT = {"kit": "incline", "slots": {
    "angle_deg": 30, "body": "cylinder", "forces": [{"kind": "weight", "label": "mg"}],
    "steps": ["a = g\\sin\\theta"]}}


def test_question_validates():
    workflow = _builtin("question.json")
    assert workflow.name == "Solve question"
    assert validate_workflow(workflow) == []


def test_preset_kit_compiles_the_planned_diagram():
    from app.workflow.nodes.preset_kit import PresetKitNode
    from app.workflow.types import NodeContext

    node = PresetKitNode()
    update = asyncio.run(node.run({"kit_draft": INCLINE_DRAFT, "title": "Incline", "audio_duration": 8.0,
                                   "narration": "It rolls.", "narration_cues": []},
                                  node.resolve_params({}), NodeContext(graph_node_id="preset_kit", visit=1)))
    assert update["preset"] and update["spec_mode"] == "v2" and '"incline"' in update["spec_json"]
    assert "class VideoScene" in update["code"]


def test_question_draws_the_planned_diagram(isolated_storage, monkeypatch):
    from app.workflow.nodes import preset_kit

    _stub_scene_io(monkeypatch, isolated_storage)

    async def planned(self, state, params, ctx):
        assert state["kit_draft"] == INCLINE_DRAFT
        spec = _spec()
        return {"preset": True, "spec_json": spec.dump_clean_json(), "code": compile_spec(spec, 8.0, mode="v2"),
                "spec_mode": "v2", "spec_path": True}

    monkeypatch.setattr(preset_kit.PresetKitNode, "run", planned)
    _, visits = _compile_and_run(isolated_storage, "question.json", kit_draft=INCLINE_DRAFT)
    assert visits == [
        ("voiceover", "next"), ("preset_kit", "next"), ("math_check", "next"),
        ("layout_check", "ok"), ("render", "ok"),
    ] + QUALITY_ACCEPT


@pytest.mark.parametrize("draft", [None, {"kit": "incline", "slots": {"angle_deg": 90}}])
def test_question_chooses_a_kit_without_a_usable_plan(isolated_storage, monkeypatch, draft):
    _stub_scene_io(monkeypatch, isolated_storage)
    _, visits = _compile_and_run(isolated_storage, "question.json", kit_draft=draft)
    assert visits[:3] == [("voiceover", "next"), ("preset_kit", "none"), ("spec_coder_kits", "next")]
