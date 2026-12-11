"""Services run the compiled default workflow (Task 8).

Every agent function the default workflow wraps is replaced by a stub, so no
LLM, TTS or Manim runs. Scene node modules call ``app.agents.scene_graph.<fn>``
through the module; studio node modules import the function object, so those
are patched on the node module.
"""
import asyncio
import json

import pytest

from app.agents import scene_graph

LEGACY_NODES = {
    "tts", "specgen", "mathcheck", "codegen", "fallback_codegen", "fix", "render",
    "merge", "critique", "accept", "fail",
}


def _run(coro):
    return asyncio.run(coro)


# --- fixtures ----------------------------------------------------------------

@pytest.fixture
def db(isolated_storage):
    from app.db.session import init_db
    from app.workflow.store import sync_builtin_default

    init_db()
    sync_builtin_default()
    return isolated_storage


def _project(*, snapshot=True, topic="Why boats float", **fields):
    from app.db.repositories import project_repo, workflow_repo

    if snapshot:
        row = workflow_repo.get_builtin()
        fields.setdefault("workflow_id", row.id)
        fields.setdefault("workflow_snapshot", row.graph_json)
    return project_repo.create(topic=topic, audience_level="beginner", status="drafting", **fields)


def _scene(project_id, idx=0, **fields):
    from app.db.repositories import scene_repo

    return scene_repo.create(
        project_id=project_id, idx=idx, title=f"Scene {idx + 1}", narration="Water pushes up.",
        visual_description="A boat on water", status="pending", **fields,
    )


class SceneStubs:
    """Stubs for every scene agent function; ``calls`` logs graph node ids in order."""

    def __init__(self, monkeypatch, *, render_fail=0, render_always_fail=False, qa_reject=0,
                 fail_scene_ids=()):
        self.calls: list[str] = []
        self.render_fail = render_fail
        self.render_always_fail = render_always_fail
        self.qa_reject = qa_reject
        self.fail_scene_ids = set(fail_scene_ids)
        self.render_fail_at: set[int] = set()
        self._counts: dict[tuple[str, str], int] = {}
        for name in ("synth_tts", "generate_spec", "mathcheck", "render_node", "merge_node",
                     "critique_node", "fix_code", "fallback_codegen", "accept_node", "fail_node"):
            monkeypatch.setattr(scene_graph, name, getattr(self, name))

    def _hit(self, graph_id, state) -> int:
        self.calls.append(graph_id)
        key = (state["scene_id"], graph_id)
        self._counts[key] = self._counts.get(key, 0) + 1
        return self._counts[key]

    @staticmethod
    def _dir(state):
        from app.config import get_settings

        return scene_graph.scene_dir(get_settings().media_dir, state["project_id"], state["scene_id"])

    async def synth_tts(self, state):
        self._hit("voiceover", state)
        return {"audio_path": None, "audio_duration": 8.0, "muted": True, "status": "coding"}

    async def generate_spec(self, state):
        self._hit("spec_coder", state)
        return {"code": "spec-code", "spec_json": '{"beats": []}', "attempts": state["attempts"] + 1,
                "status": "rendering", "treatment_md": "treatment"}

    async def mathcheck(self, state):
        self._hit("math_check", state)
        return {}

    async def render_node(self, state):
        n = self._hit("render", state)
        if (self.render_always_fail or n <= self.render_fail or n in self.render_fail_at
                or state["scene_id"] in self.fail_scene_ids):
            return {"error": f"boom {n}", "video_path": None, "status": "rendering"}
        return {"error": None, "video_path": str(self._dir(state) / "render.mp4"), "status": "merging"}

    async def merge_node(self, state):
        self._hit("merge", state)
        return {"video_path": str(self._dir(state) / "scene_final.mp4"), "duration_s": 8.0,
                "error": None, "status": "merging"}

    async def critique_node(self, state):
        n = self._hit("vision_qa", state)
        if n <= self.qa_reject:
            return {"critiqued": True, "qa_attempts": n, "qa_exhausted": False,
                    "error": "visual QA rejected the animation: overlap", "qa_issues": ["overlap"]}
        return {"critiqued": True, "qa_attempts": n, "qa_exhausted": False, "error": None}

    async def fix_code(self, state):
        self._hit("fixer", state)
        # The real fix_code clears spec_json (the fixed code is raw Manim).
        return {"code": "fixed-code", "attempts": state["attempts"] + 1, "status": "rendering",
                "spec_json": None}

    async def fallback_codegen(self, state):
        self._hit("fallback_coder", state)
        return {"code": "raw-code", "attempts": state["attempts"] + 1, "status": "rendering",
                "fell_back": True, "spec_json": None}

    def accept_node(self, state):
        self._hit("accept_scene", state)
        return {"status": "ready", "error": None}

    def fail_node(self, state):
        self._hit("fail_scene", state)
        return {"status": "failed", "video_path": None, "duration_s": None}


async def _run_scene(scene, events=None):
    from app.workflow.runner import run_scene_workflow
    from app.workflow.store import load_default_workflow

    async def on_update(event):
        if events is not None:
            events.append(event)

    return await run_scene_workflow(
        load_default_workflow(), scene, context="", project_topic="boats", recent_specs="",
        on_update=on_update,
    )


# --- scene parity --------------------------------------------------------------

def test_default_scene_happy_path_visits(db, monkeypatch):
    stubs = SceneStubs(monkeypatch)
    p = _project()
    s = _scene(p.id)
    result = _run(_run_scene(s))
    assert stubs.calls == ["voiceover", "spec_coder", "math_check", "render", "merge", "vision_qa",
                           "accept_scene"]
    assert result["status"] == "ready"
    assert result["manim_code"] == "spec-code"
    assert result["video_path"].endswith("scene_final.mp4")
    assert result["attempts"] == 1
    assert result["error"] is None
    assert result["spec_json"] == '{"beats": []}'
    assert result["treatment_md"] == "treatment"


def test_default_scene_spec_failure_falls_back_once(db, monkeypatch):
    stubs = SceneStubs(monkeypatch, render_fail=1)
    p = _project()
    result = _run(_run_scene(_scene(p.id)))
    assert stubs.calls == ["voiceover", "spec_coder", "math_check", "render", "fallback_coder", "render",
                           "merge", "vision_qa", "accept_scene"]
    assert result["status"] == "ready"
    assert result["manim_code"] == "raw-code"
    assert result["spec_json"] is None


def test_default_scene_qa_reject_then_pass(db, monkeypatch):
    stubs = SceneStubs(monkeypatch, qa_reject=1)
    p = _project()
    result = _run(_run_scene(_scene(p.id)))
    assert stubs.calls == ["voiceover", "spec_coder", "math_check", "render", "merge", "vision_qa",
                           "fixer", "render", "merge", "vision_qa", "accept_scene"]
    assert result["status"] == "ready"
    assert result["manim_code"] == "fixed-code"


def test_default_scene_qa_reject_then_render_error_falls_back(db, monkeypatch):
    # Parity with the old after_render: on the spec path, a render error goes to
    # the fallback coder even after the fixer cleared spec_json.
    stubs = SceneStubs(monkeypatch, qa_reject=1)
    stubs.render_fail_at = {2}
    p = _project()
    result = _run(_run_scene(_scene(p.id)))
    assert stubs.calls == ["voiceover", "spec_coder", "math_check", "render", "merge", "vision_qa",
                           "fixer", "render", "fallback_coder", "render", "merge", "vision_qa",
                           "accept_scene"]
    assert result["status"] == "ready"
    assert result["manim_code"] == "raw-code"


def test_default_scene_render_gives_up_after_5(db, monkeypatch):
    stubs = SceneStubs(monkeypatch, render_always_fail=True)
    p = _project()
    result = _run(_run_scene(_scene(p.id)))
    assert stubs.calls.count("render") == 5
    assert stubs.calls == ["voiceover", "spec_coder", "math_check",
                           "render", "fallback_coder",
                           "render", "fixer", "render", "fixer", "render", "fixer", "render",
                           "fail_scene"]
    assert result["status"] == "failed"
    assert result["video_path"] is None
    assert result["error"] == "boom 5"


# --- studio parity ---------------------------------------------------------------

def _storyboard(n=4):
    return {"title": "Boats", "hook": None, "scenes": [
        {"title": f"S{i}", "narration": f"N{i}", "visual_description": f"V{i}"} for i in range(n)
    ]}


class StudioStubs:
    def __init__(self, monkeypatch, *, approve_on=None, scenes=4):
        import app.workflow.nodes.director as director
        import app.workflow.nodes.producer_review as producer
        import app.workflow.nodes.researcher as researcher
        import app.workflow.nodes.writer as writer

        self.calls: list[str] = []
        self.approve_on = approve_on
        self.scenes = scenes
        self.revisions_seen: list[int] = []
        monkeypatch.setattr(researcher, "research_node", self.research)
        monkeypatch.setattr(writer, "write_node", self.write)
        monkeypatch.setattr(director, "direct_node", self.direct)
        monkeypatch.setattr(producer, "review_node", self.review)

    async def research(self, state):
        self.calls.append("researcher")
        return {"research_brief": None}

    async def write(self, state):
        self.calls.append("writer")
        return {"outline": {"key_ideas": ["buoyancy"]}}

    async def direct(self, state):
        self.calls.append("director")
        self.revisions_seen.append(state["revisions"])
        return {"storyboard": _storyboard(self.scenes), "issues": []}

    async def review(self, state):
        self.calls.append("producer_review")
        n = self.calls.count("producer_review")
        approved = self.approve_on is not None and n >= self.approve_on
        return {"approved": approved, "issues": [] if approved else ["too long"]}


def test_default_studio_revises_twice_then_proceeds(db, monkeypatch):
    from app.workflow.runner import run_studio_workflow
    from app.workflow.store import load_default_workflow

    stubs = StudioStubs(monkeypatch)  # producer never approves
    p = _project()
    storyboard, outline = _run(run_studio_workflow(load_default_workflow(), p.id, p.topic, "beginner", None))
    assert stubs.calls == ["researcher", "writer", "director", "producer_review", "director",
                           "producer_review", "director", "producer_review"]
    assert stubs.revisions_seen == [0, 1, 2]
    assert len(storyboard.scenes) == 4
    assert outline == {"key_ideas": ["buoyancy"]}


# --- events --------------------------------------------------------------------------

def test_events_keep_legacy_node_names_and_add_graph_node_id(db, monkeypatch):
    from app.pipeline.events import history
    from app.services import production_service

    SceneStubs(monkeypatch, qa_reject=1)
    p = _project()
    s = _scene(p.id)
    assert _run(production_service.produce_scene(s)) is True

    wf_events = [e for e in history(p.id) if e["type"] == "workflow"]
    assert [e["node"] for e in wf_events] == ["tts", "specgen", "mathcheck", "render", "merge", "critique",
                                              "fix", "render", "merge", "critique", "accept"]
    assert {e["node"] for e in wf_events} <= LEGACY_NODES
    for e in wf_events:
        assert {"type", "agent", "node", "message", "details", "scene_id", "scene_idx",
                "graph_node_id", "visit", "branch"} <= set(e)
        assert e["scene_id"] == s.id and e["scene_idx"] == 0
    by_node = [(e["graph_node_id"], e["visit"], e["branch"], e["agent"]) for e in wf_events]
    assert by_node[0] == ("voiceover", 1, "next", "Voice Artist")
    assert by_node[3] == ("render", 1, "ok", "Renderer")

    lifecycle = [e for e in history(p.id) if e["type"] == "node_run"]
    assert {e["run_id"] for e in lifecycle} == {lifecycle[0]["run_id"]}
    assert [(e["visit"], e["status"]) for e in lifecycle if e["graph_node_id"] == "render"] == [
        (1, "running"), (1, "done"), (2, "running"), (2, "done"),
    ]
    assert by_node[5] == ("vision_qa", 1, "reject", "Vision Critic")
    assert by_node[6] == ("fixer", 1, "next", "Fixer")
    assert by_node[7] == ("render", 2, "ok", "Renderer")
    assert by_node[10] == ("accept_scene", 1, None, "Producer")
    assert wf_events[3]["message"] == production_service._workflow_message("render", {})
    assert wf_events[5]["details"]["qa_issues"] == ["overlap"]
    assert wf_events[5]["details"]["error"].startswith("visual QA rejected")

    from app.db.repositories import scene_repo

    stored = scene_repo.get(s.id)
    assert stored.status == "ready"
    assert stored.treatment_md == "treatment"


def test_qa_warning_survives_to_result_event_and_db(db, monkeypatch):
    from app.db.repositories import scene_repo
    from app.pipeline.events import history
    from app.services import production_service

    warning = "visual QA unavailable: test"
    SceneStubs(monkeypatch)

    async def critique_skipped(state):
        return {"critiqued": True, "error": None, "qa_warning": warning}

    monkeypatch.setattr(scene_graph, "critique_node", critique_skipped)
    p = _project()
    s = _scene(p.id)

    result = _run(_run_scene(s))
    assert result["qa_warning"] == warning

    s2 = _scene(p.id, idx=1)
    assert _run(production_service.produce_scene(s2)) is True
    critiques = [e for e in history(p.id)
                 if e["type"] == "workflow" and e["node"] == "critique" and e["scene_id"] == s2.id]
    assert critiques and critiques[0]["message"].startswith("Visual QA was skipped")
    assert scene_repo.get(s2.id).qa_warning == warning


# --- persistence ------------------------------------------------------------------------

def test_project_creation_stores_snapshot(db):
    from app.db.repositories import workflow_repo
    from app.services.storyboard_service import create_project

    row = workflow_repo.get_default()
    project = create_project("Why boats float", "beginner", None)
    assert project.workflow_id == row.id
    assert project.workflow_snapshot == row.graph_json

    custom = workflow_repo.create(name="Mine", description="", graph_json=row.graph_json,
                                  is_default=False, builtin=False)
    chosen = create_project("Why boats float", "beginner", None, workflow_id=custom.id)
    assert chosen.workflow_id == custom.id

    with pytest.raises(ValueError):
        create_project("Why boats float", "beginner", None, workflow_id="nope")


def test_create_endpoint_accepts_workflow_id(db, monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as main
    from app.config import get_settings
    from app.db.repositories import project_repo, workflow_repo

    monkeypatch.setenv("ANIMIND_GROQ_API_KEY", "test-key")
    get_settings.cache_clear()
    monkeypatch.setattr(main, "start_storyboard", lambda _pid: None)
    row = workflow_repo.get_default()
    with TestClient(main.app) as client:
        missing = client.post("/api/projects", json={"topic": "Why boats float", "workflow_id": "nope"})
        assert missing.status_code == 404
        ok = client.post("/api/projects", json={"topic": "Why boats float", "workflow_id": row.id})
        assert ok.status_code == 200
        default = client.post("/api/projects", json={"topic": "Why boats float"})
        assert default.status_code == 200
    assert project_repo.get(ok.json()["id"]).workflow_id == row.id
    assert project_repo.get(default.json()["id"]).workflow_snapshot == row.graph_json


def _snapshot_with(**for_each_params):
    from app.workflow.store import load_default_workflow

    wf = load_default_workflow()
    wf.node("for_each_scene").params.update(for_each_params)
    return json.dumps(wf.model_dump(mode="json"))


def test_generate_storyboard_uses_snapshot_max_scenes_and_saves_outline(db, monkeypatch):
    from app.db.repositories import project_repo, scene_repo
    from app.services.storyboard_service import generate_storyboard

    StudioStubs(monkeypatch, approve_on=1, scenes=1)
    p = _project(workflow_snapshot=_snapshot_with(max_scenes=2))
    _run(generate_storyboard(p.id))
    scenes = scene_repo.list_for_project(p.id)
    assert [s.title for s in scenes] == ["S0"]
    assert json.loads(project_repo.get(p.id).outline_json) == {"key_ideas": ["buoyancy"]}


def test_storyboard_over_limit_is_never_saved_as_a_truncated_video(db, monkeypatch):
    from app.db.repositories import project_repo, scene_repo
    from app.services.storyboard_service import generate_storyboard

    StudioStubs(monkeypatch, approve_on=1, scenes=4)
    project = _project(workflow_snapshot=_snapshot_with(max_scenes=2))
    _run(generate_storyboard(project.id))
    assert scene_repo.list_for_project(project.id) == []
    assert project_repo.get(project.id).status == "failed"
    assert "allows 2" in project_repo.get(project.id).error


def test_regenerate_legacy_project_uses_default_snapshot(db, monkeypatch):
    from app.db.repositories import node_run_repo, project_repo, scene_repo
    from app.services import production_service

    stubs = SceneStubs(monkeypatch)
    stitched = []

    async def fake_restitch(pid):
        stitched.append(pid)

    monkeypatch.setattr(production_service, "restitch", fake_restitch)
    p = _project(snapshot=False)
    assert project_repo.get(p.id).workflow_snapshot is None
    s0 = _scene(p.id, 0)
    s1 = _scene(p.id, 1)
    _run(production_service.regenerate_scene(p.id, s1.id))

    assert stitched == [p.id]
    assert project_repo.get(p.id).status != "failed"
    assert scene_repo.get(s1.id).status == "ready"
    assert stubs.calls[-1] == "accept_scene"
    runs = [r for r in node_run_repo.list_for_project(p.id) if r.scene_id == s1.id]
    assert {r.graph_node_id for r in runs} == {"voiceover", "spec_coder", "math_check", "render", "merge",
                                               "vision_qa", "accept_scene"}
    assert scene_repo.get(s0.id).status == "pending"  # before the regenerated scene: untouched


def test_node_runs_written_per_visit(db, monkeypatch):
    from app.db.repositories import node_run_repo

    SceneStubs(monkeypatch, qa_reject=1)
    p = _project()
    s = _scene(p.id)
    _run(_run_scene(s))
    runs = node_run_repo.list_for_project(p.id)
    assert all(r.status in ("done", "skipped") for r in runs), [(r.graph_node_id, r.status) for r in runs]
    assert all(r.scene_id == s.id for r in runs)
    keys = sorted((r.graph_node_id, r.visit) for r in runs)
    assert len(keys) == len(set(keys)) == 11
    by_key = {(r.graph_node_id, r.visit): r for r in runs}
    assert by_key[("render", 1)].branch == "ok"
    assert by_key[("render", 2)].branch == "ok"
    assert by_key[("vision_qa", 1)].branch == "reject"
    assert by_key[("vision_qa", 2)].branch == "pass"
    assert by_key[("fixer", 1)].node_type == "fixer"
    assert by_key[("accept_scene", 1)].branch is None
    assert by_key[("vision_qa", 1)].finished_at is not None


def test_db_recorder_pairs_running_and_finish_records(db):
    from datetime import datetime, timezone

    from app.db.repositories import node_run_repo
    from app.workflow.runner import db_recorder
    from app.workflow.types import NodeRunRecord

    p = _project()
    rec = db_recorder(p.id, None)
    now = datetime.now(timezone.utc)
    base = dict(project_id=p.id, graph_node_id="writer", node_type="writer", started_at=now)

    async def go():
        await rec(NodeRunRecord(visit=1, status="running", **base))
        await rec(NodeRunRecord(visit=2, status="running", **base))
        await rec(NodeRunRecord(visit=2, status="failed", finished_at=now, summary={"error": "x"}, **base))
        await rec(NodeRunRecord(visit=1, status="done", finished_at=now, **base))

    _run(go())
    runs = {r.visit: r for r in node_run_repo.list_for_project(p.id)}
    assert len(runs) == 2
    assert runs[1].status == "done"
    assert runs[2].status == "failed" and json.loads(runs[2].summary_json) == {"error": "x"}


# --- for_each_scene.stop_on_failure ---------------------------------------------------------

def test_stop_on_failure_true_stops_after_failed_scene(db, monkeypatch):
    from app.db.repositories import scene_repo
    from app.services import production_service

    p = _project()
    scenes = [_scene(p.id, i) for i in range(3)]
    stubs = SceneStubs(monkeypatch, fail_scene_ids={scenes[0].id})
    results = _run(production_service._produce_sequential(scenes))
    assert results == {0: False, 1: False, 2: False}
    assert "accept_scene" not in stubs.calls
    assert scene_repo.get(scenes[1].id).status == "pending"


def test_stop_on_failure_false_keeps_producing_and_project_fails(db, monkeypatch):
    from app.db.repositories import project_repo, scene_repo
    from app.services import production_service

    p = _project(workflow_snapshot=_snapshot_with(stop_on_failure=False))
    scenes = [_scene(p.id, i) for i in range(3)]
    SceneStubs(monkeypatch, fail_scene_ids={scenes[0].id})
    results = _run(production_service._produce_sequential(scenes))
    assert results == {0: False, 1: True, 2: True}
    assert scene_repo.get(scenes[2].id).status == "ready"

    stitched = []

    async def fake_restitch(pid):
        stitched.append(pid)

    monkeypatch.setattr(production_service, "restitch", fake_restitch)
    _run(production_service.produce_project(p.id))
    assert stitched == []  # no partial stitch
    project = project_repo.get(p.id)
    assert project.status == "failed"
    assert "1" in project.error


# --- env settings inherited by default params (final review item 2) --------------------

def test_settings_keyed_params_default_to_none():
    from app.workflow.registry import default_registry, load_builtin_nodes

    load_builtin_nodes()
    keep = {("for_each_scene", "max_scenes")}  # router limit owned by the workflow
    for cls in default_registry.all():
        for spec in cls.params:
            if spec.settings_key and (cls.type, spec.name) not in keep:
                assert spec.default is None, (cls.type, spec.name)
                assert spec.settings_key not in cls.settings_overrides(cls.resolve_params({}))


def test_env_vision_critique_false_respected_by_default_workflow(db, monkeypatch):
    from app.config import get_settings
    from app.db.repositories import node_run_repo

    stubs = SceneStubs(monkeypatch)
    seen = []

    async def critique(state):
        stubs.calls.append("vision_qa")
        seen.append(get_settings().vision_critique)
        return {"critiqued": True, "error": None}

    monkeypatch.setattr(scene_graph, "critique_node", critique)
    monkeypatch.setenv("ANIMIND_VISION_CRITIQUE", "false")
    get_settings.cache_clear()
    p = _project()
    result = _run(_run_scene(_scene(p.id)))
    assert seen == [False]
    assert result["status"] == "ready"
    runs = {r.graph_node_id: r for r in node_run_repo.list_for_project(p.id)}
    assert runs["vision_qa"].status == "skipped"
    assert runs["render"].status == "done"


@pytest.mark.parametrize(
    "env,stub,attr",
    [
        ("ANIMIND_MATH_EXPERT_ENABLED", "mathcheck", "math_expert_enabled"),
        ("ANIMIND_TTS_VOICE", "synth_tts", "tts_voice"),
    ],
)
def test_env_scene_settings_respected_by_default_workflow(db, monkeypatch, env, stub, attr):
    from app.config import get_settings

    stubs = SceneStubs(monkeypatch)
    seen = []
    original = getattr(stubs, stub)

    async def spy(state):
        seen.append(getattr(get_settings(), attr))
        return await original(state)

    monkeypatch.setattr(scene_graph, stub, spy)
    value = "diana" if attr == "tts_voice" else "false"
    monkeypatch.setenv(env, value)
    get_settings.cache_clear()
    p = _project()
    _run(_run_scene(_scene(p.id)))
    assert seen == ["diana" if attr == "tts_voice" else False]


def test_env_tts_disabled_respected_by_default_workflow(db, monkeypatch):
    from app.config import get_settings
    from app.db.repositories import node_run_repo, scene_repo
    from app.pipeline.events import history
    from app.services import production_service

    stubs = SceneStubs(monkeypatch)
    monkeypatch.setenv("ANIMIND_TTS_ENABLED", "false")
    get_settings.cache_clear()
    p = _project()
    s = _scene(p.id)
    assert _run(production_service.produce_scene(s)) is True
    assert "voiceover" not in stubs.calls
    runs = {r.graph_node_id: r for r in node_run_repo.list_for_project(p.id)}
    assert runs["voiceover"].status == "skipped"
    statuses = [e["status"] for e in history(p.id) if e.get("type") == "scene" and e.get("scene_id") == s.id]
    assert statuses and statuses[0] == "coding"
    assert scene_repo.get(s.id).status == "ready"


def test_first_scene_status_follows_snapshot_voiceover(db, monkeypatch):
    from app.pipeline.events import history
    from app.services import production_service
    from app.workflow.store import load_default_workflow

    SceneStubs(monkeypatch)
    wf = load_default_workflow()
    wf.node("voiceover").params["enabled"] = False
    p = _project(workflow_snapshot=json.dumps(wf.model_dump(mode="json")))
    s = _scene(p.id)
    assert _run(production_service.produce_scene(s)) is True  # tts_enabled is True in env
    statuses = [e["status"] for e in history(p.id) if e.get("type") == "scene" and e.get("scene_id") == s.id]
    assert statuses[0] == "coding"


def test_env_research_disabled_respected_by_default_workflow(db, monkeypatch):
    from app.config import get_settings, settings_overlay
    from app.workflow.nodes import researcher
    from app.workflow.registry import get_node_type
    from app.workflow.store import load_default_workflow
    from app.workflow.types import NodeContext

    seen = []

    async def fake_research(state):
        seen.append(get_settings().research_enabled)
        return {"research_brief": None}

    monkeypatch.setattr(researcher, "research_node", fake_research)
    monkeypatch.setenv("ANIMIND_RESEARCH_ENABLED", "false")
    get_settings.cache_clear()
    cls = get_node_type("researcher")
    params = cls.resolve_params(load_default_workflow().node("researcher").params)
    with settings_overlay(**cls.settings_overrides(params)):
        _run(cls().run({"topic": "t"}, params, NodeContext(graph_node_id="researcher", visit=1)))
    assert seen == [False]


def test_api_config_reports_effective_values(db, monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as main
    from app.config import get_settings
    from app.db.repositories import workflow_repo
    from app.workflow.types import Workflow

    monkeypatch.setenv("ANIMIND_VISION_CRITIQUE", "false")
    monkeypatch.setenv("ANIMIND_TTS_PROVIDER", "kokoro")
    monkeypatch.setenv("ANIMIND_TTS_VOICE", "diana")
    monkeypatch.setenv("ANIMIND_MATH_EXPERT_ENABLED", "false")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        cfg = client.get("/api/config").json()
    assert cfg["workflow"]["name"] == "Default"
    assert cfg["vision"]["enabled"] is False
    assert cfg["models"]["vision"] is None
    assert cfg["tts"]["provider"] == "kokoro"
    assert cfg["tts"]["voice"] == "af_bella"
    assert cfg["tts"]["enabled"] is True
    assert cfg["math_expert"]["enabled"] is False
    assert cfg["codegen_mode"] == "spec"

    # An explicit param on the default workflow wins over the env.
    row = workflow_repo.get_default()
    wf = Workflow.model_validate_json(row.graph_json)
    wf.node("vision_qa").params["enabled"] = True
    wf.node("voiceover").params["voice"] = "troy"
    workflow_repo.update(row.id, name="Mine", graph_json=json.dumps(wf.model_dump(mode="json")))
    with TestClient(main.app) as client:
        cfg = client.get("/api/config").json()
    assert cfg["workflow"]["name"] == "Mine"
    assert cfg["vision"]["enabled"] is True
    assert cfg["models"]["vision"] == get_settings().vision_model
    assert cfg["tts"]["voice"] == "am_fenrir"


# --- artifacts (final review item 3) -----------------------------------------------------

def test_node_run_artifacts_are_media_relative_and_per_visit(db, monkeypatch):
    from app.db.repositories import node_run_repo

    stubs = SceneStubs(monkeypatch, qa_reject=1)
    original = stubs.render_node

    async def render(state):
        out = await original(state)
        if out["video_path"]:
            path = SceneStubs._dir(state) / "render.mp4"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"render {stubs.calls.count('render')}")
        return out

    monkeypatch.setattr(scene_graph, "render_node", render)
    p = _project()
    s = _scene(p.id)
    _run(_run_scene(s))
    runs = {(r.graph_node_id, r.visit): json.loads(r.artifacts_json) for r in node_run_repo.list_for_project(p.id)}
    base = f"{p.id}/scenes/{s.id}/runs"
    assert runs[("render", 1)] == {"video": f"{base}/render-1.mp4"}
    assert runs[("render", 2)] == {"video": f"{base}/render-2.mp4"}
    assert runs[("spec_coder", 1)] == {"code": f"{base}/spec_coder-1.py", "spec": f"{base}/spec_coder-1.spec.json"}
    assert runs[("fixer", 1)] == {"code": f"{base}/fixer-1.py"}
    from app.storage import resolve_stored

    assert resolve_stored(runs[("render", 1)]["video"]).read_text() == "render 1"
    assert resolve_stored(runs[("render", 2)]["video"]).read_text() == "render 2"


# --- events carry the node run (final review item 4) -------------------------------------

def test_studio_node_publish_carries_graph_node_id(db, monkeypatch):
    import app.workflow.nodes.director as director
    import app.workflow.nodes.writer as writer
    from app.agents import studio_graph
    from app.pipeline.events import history, publish
    from app.prompts.writer import ScriptOutline
    from app.workflow.runner import run_studio_workflow
    from app.workflow.store import load_default_workflow

    stubs = StudioStubs(monkeypatch, approve_on=2)

    async def fake_structured(llm, messages, schema, **k):
        return ScriptOutline.model_construct(key_ideas=["buoyancy"])

    # the real writer agent publishes its own "Outlined ..." workflow event
    monkeypatch.setattr(writer, "write_node", studio_graph.write_node)
    monkeypatch.setattr(studio_graph, "structured_call", fake_structured)
    monkeypatch.setattr(studio_graph, "planner_llm", lambda: None)

    async def direct(state):
        out = await stubs.direct(state)
        await publish(state["project_id"], {"type": "storyboard", "project_id": state["project_id"]})
        await publish(state["project_id"], {"type": "workflow", "node": "direct", "graph_node_id": "keep",
                                            "visit": 42})
        return out

    monkeypatch.setattr(director, "direct_node", direct)
    p = _project()
    _run(run_studio_workflow(load_default_workflow(), p.id, "Why boats float", "beginner", None))
    _run(publish(p.id, {"type": "workflow", "node": "after"}))

    events = history(p.id)
    (written,) = [e for e in events if e.get("node") == "write"]
    assert (written["graph_node_id"], written["visit"]) == ("writer", 1)
    assert written["agent"] == "Writer"
    storyboard = [e for e in events if e["type"] == "storyboard"]
    assert storyboard and all("graph_node_id" not in e and "visit" not in e for e in storyboard)
    kept = [e for e in events if e.get("node") == "direct"]
    assert [(e["graph_node_id"], e["visit"]) for e in kept] == [("keep", 42), ("keep", 42)]
    (after,) = [e for e in events if e.get("node") == "after"]
    assert "graph_node_id" not in after and "visit" not in after
