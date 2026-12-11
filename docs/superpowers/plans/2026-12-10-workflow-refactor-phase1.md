# Workflow Refactor (Phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild AniMind's pipeline from self-contained node modules compiled from a workflow JSON, record every node run, and add an evaluation runner, with no visible change to the existing UI.

**Architecture:** A new `backend/app/workflow/` package holds node types (thin wrappers around the existing agent functions), a validator, and a compiler that turns a `Workflow` into LangGraph graphs for the studio and scene scopes. Project-scope nodes (storyboard gate, per-scene loop, stitch, project failure) stay orchestrated by the services. Node params reach existing code through a settings overlay (ContextVar) and a prompt-override helper.

**Tech Stack:** Python 3.13, FastAPI, LangGraph, Pydantic v2, SQLAlchemy + Alembic, pytest, `uv`.

**Spec:** `docs/superpowers/specs/2026-12-10-workflow-editor-design.md` (Phase 1 = §8 Phase 1; design details in §5, calls in §5.9).

## Global Constraints

- All commands run from `backend/` with `uv run`. Full suite: `uv run pytest -q` (186 tests pass before this work; all must still pass, updated only where a test targets a deleted builder).
- Existing UI must keep working unchanged: workflow events keep `type:"workflow"`, `agent`, `node`, `message`, `details`, `scene_id`, `scene_idx`; `node` keeps today's legacy names (`tts`, `specgen`, `mathcheck`, `codegen`, `fallback_codegen`, `fix`, `render`, `merge`, `critique`, `accept`, `fail`, `research`, `write`, `direct`, `review`). New fields only: `graph_node_id`, `visit`, `branch`.
- Do not change the bodies of the existing agent functions in `app/agents/` beyond: prompt lookups via `prompt_override(...)` (Task 4/5), and `critique_scene(..., frames_dir=...)` (Task 4).
- Default params equal today's settings: `max_revisions=2`, `render.max_attempts=5`, `vision_qa.max_attempts=3`, `for_each_scene.max_scenes=4`, `stop_on_failure=true`, voiceover/math/research/vision enabled.
- Loop limits count the router's own visits (`visits[node_id]`); LangGraph `recursion_limit=60` per scope run is the hard cap.
- Single job at a time (`job_manager`) is unchanged.
- No new third-party dependencies.

## Review Focus

1. A legacy project (no `workflow_snapshot`) regenerated after the upgrade must run the built-in default v1, not crash on `None` → owned by Task 8 (`test_regenerate_legacy_project_uses_default_snapshot`).
2. A workflow whose scene group reaches `render` without any code producer must be rejected with a message naming `render` and `code`, not fail mid-run → Task 3 (`test_missing_code_producer_rejected`).
3. Two nodes of the same type (e.g. two `fixer`s) must keep separate visit counters and separate `node_runs` rows → Task 6 (`test_duplicate_node_types_count_visits_separately`).
4. Vision QA unavailable (fail-open, `qa_warning` set) must take the `pass` branch and still record the skip reason in the node run summary → Task 4 (`test_vision_qa_skip_takes_pass_branch`).
5. Backend restart mid-run: `node_runs` rows with status `running` must be closed as `failed` (reason "interrupted") at startup, matching the existing in-flight reset → Task 7 (`test_startup_closes_running_node_runs`).

---

### Task 1: Settings overlay, prompt overrides, model-keyed LLM caches

**Files:**
- Modify: `backend/app/config.py` (lines 82–84 `get_settings`)
- Modify: `backend/app/agents/llm.py` (`coder_llm`, `spec_llm`, `fallback_llm` caches)
- Create: `backend/app/workflow/__init__.py` (empty), `backend/app/workflow/overrides.py`
- Test: `backend/tests/test_workflow_overrides.py`

**Interfaces:**
- Produces: `app.config.settings_overlay(**values) -> ContextManager[None]`; `get_settings()` returns `base.model_copy(update=overlay)` when an overlay is active, else the cached base; `get_settings.cache_clear()` still works (tests call it).
- Produces: `app.workflow.overrides.prompt_override(key: str, default: str) -> str` and `app.workflow.overrides.prompt_overrides(mapping: dict[str, str | None]) -> ContextManager[None]` (None values ignored; nested contexts merge).
- Produces: `coder_llm()`, `spec_llm()`, `fallback_llm(temperature=0.3)` keep their signatures but cache per model name (e.g. inner `_coder_llm_for(model: str)` with `@lru_cache`).

- [ ] **Step 1: Write failing tests** — `test_overlay_overrides_and_restores` (inside `settings_overlay(max_scene_retries=2)` → `get_settings().max_scene_retries == 2`; after exit → `5`), `test_overlay_nests_and_is_task_local` (two `asyncio` tasks with different overlays see their own values), `test_overlay_visible_in_to_thread` (`asyncio.to_thread(lambda: get_settings().coder_model)` sees overlay), `test_cache_clear_still_resets_base` (monkeypatch env `ANIMIND_MAX_SCENES=7`, `get_settings.cache_clear()`, value 7), `test_prompt_override_default_and_override`, `test_coder_llm_follows_model_overlay` (under `settings_overlay(coder_model="m-x")`, `coder_llm().model_name == "m-x"`; outside it equals the base model).
- [ ] **Step 2: Run** `uv run pytest tests/test_workflow_overrides.py -v` — expect FAIL (ImportError `settings_overlay`).
- [ ] **Step 3: Implement** — ContextVar `_overlay: ContextVar[dict | None]`; base `@lru_cache _base_settings()`; `get_settings` is a plain function with attribute `cache_clear = _base_settings.cache_clear`. Same ContextVar pattern for prompt overrides.
- [ ] **Step 4: Run** the new tests, then `uv run pytest -q` — expect all PASS.
- [ ] **Step 5: Commit** `feat(workflow): settings overlay, prompt overrides, model-keyed LLM caches`.

### Task 2: Workflow types and node registry

**Files:**
- Create: `backend/app/workflow/types.py`, `backend/app/workflow/registry.py`, `backend/app/workflow/nodes/__init__.py` (empty package; never edited by later tasks)
- Test: `backend/tests/test_workflow_types.py`

**Interfaces:**
- Produces (`types.py`):
  - `ParamSpec(BaseModel)`: `name: str`, `type: Literal["bool","int","str","text","select"]`, `default: Any`, `label: str`, `options: list[str] | None = None`, `min: int | None = None`, `max: int | None = None`, `settings_key: str | None = None`, `prompt_key: str | None = None`.
  - `WorkflowNode(BaseModel)`: `id: str`, `type: str`, `params: dict[str, Any] = {}`, `position: tuple[float, float] = (0.0, 0.0)`, `parent: str | None = None`.
  - `WorkflowEdge(BaseModel)`: `id: str`, `source: str`, `source_branch: str = "next"`, `target: str`.
  - `Workflow(BaseModel)`: `version: int = 1`, `name: str`, `description: str = ""`, `nodes: list[WorkflowNode]`, `edges: list[WorkflowEdge]`; helper methods `node(id) -> WorkflowNode`, `out_edges(id) -> list[WorkflowEdge]`, `children(group_id) -> list[WorkflowNode]`.
  - `Scope = Literal["studio", "scene", "project"]`; `Kind = Literal["graph", "orchestrated"]`.
  - `NodeContext(BaseModel)`: `graph_node_id: str`, `visit: int`, `project_id: str | None`, `scene_id: str | None`, `workdir: Path | None`.
  - `NodeType` (ABC) with ClassVars `type`, `label`, `category`, `scope`, `kind="graph"`, `legacy_name`, `agent_label`, `requires: tuple[str, ...] = ()`, `produces: tuple[str, ...] = ()`, `branches: tuple[str, ...] = ("next",)` (`()` = terminal), `loop_limits: dict[str, str] = {}` (branch → param name), `params: tuple[ParamSpec, ...] = ()`; methods `async run(self, state: dict, params: dict, ctx: NodeContext) -> dict`, `choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str` (default `"next"`), `artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]` (default `{}`), classmethods `resolve_params(raw: dict) -> dict` (defaults merged; unknown keys → `ValueError`; ints clamped to min/max), `settings_overrides(params) -> dict` (from `settings_key`), `prompt_map(params) -> dict[str, str | None]` (from `prompt_key`), `describe() -> dict` (JSON for `/api/node-types` in Phase 2).
  - `NodeRunRecord(BaseModel)`: `project_id: str`, `scene_id: str | None`, `graph_node_id: str`, `node_type: str`, `visit: int`, `status: Literal["running","done","failed","skipped"]`, `branch: str | None`, `started_at: datetime`, `finished_at: datetime | None`, `summary: dict`, `artifacts: dict[str, str]`.
  - `RunRecorder = Callable[[NodeRunRecord], Awaitable[None]]`.
- Produces (`registry.py`): `class Registry` with `register(cls) -> cls` (duplicate type → `ValueError`), `get(type_name: str) -> type[NodeType]` (unknown → `KeyError`), `all() -> list[type[NodeType]]`; module-level `default_registry = Registry()` and delegating functions `register` (decorator), `get_node_type`, `all_node_types`; `load_builtin_nodes() -> None` imports every module in `app.workflow.nodes` via `pkgutil.iter_modules` (idempotent), so node modules self-register without editing `nodes/__init__.py`.

- [ ] **Step 1: Failing tests** — `test_workflow_roundtrip_json`, `test_resolve_params_fills_defaults_and_rejects_unknown`, `test_resolve_params_clamps_int`, `test_settings_overrides_and_prompt_map_from_param_specs`, `test_register_duplicate_type_raises`, `test_describe_lists_branches_and_params`. Use throwaway `NodeType` subclasses defined in the test.
- [ ] **Step 2: Run** `uv run pytest tests/test_workflow_types.py -v` — expect FAIL.
- [ ] **Step 3: Implement** both files.
- [ ] **Step 4: Run** — expect PASS.
- [ ] **Step 5: Commit** `feat(workflow): workflow model, node type base class, registry`.

### Task 3: Validator

**Files:**
- Create: `backend/app/workflow/validator.py`
- Test: `backend/tests/test_workflow_validator.py`

**Interfaces:**
- Consumes: Task 2 types and registry.
- Produces: `ValidationIssue(BaseModel)`: `code: str`, `message: str`, `node_id: str | None = None`, `edge_id: str | None = None`; `validate_workflow(wf: Workflow, registry: Registry | None = None) -> list[ValidationIssue]` (None → `default_registry` after `load_builtin_nodes()`; empty list = valid); `SCENE_INITIAL_KEYS` and `STUDIO_INITIAL_KEYS` (frozensets) for data-flow analysis.
- Rules (spec §5.4, §5.9.4) with these codes: `unknown_type`, `unknown_branch`, `cardinality` (exactly one each of `topic_input`, `storyboard_gate`, `for_each_scene`, `stitch`, `fail_project`; group has ≥1 `accept_scene` and ≥1 `fail_scene`), `scope` (scene-scope nodes must have `parent` = the `for_each_scene` id; others must not; only `for_each_scene.each` may enter the group and only group terminals end it), `branch_unconnected`, `branch_multi`, `unreachable`, `unbounded_cycle` (removing every edge whose `source_branch` is in its source type's `loop_limits` must leave each scope acyclic), `missing_input` (forward must-analysis: a node's `requires` ⊆ keys produced on every path from the scope entry; studio initial keys `topic, audience_level, subject, project_id`; scene initial keys `project_id, scene_id, scene_idx, title, narration, visual_description, project_topic, context, recent_specs`).
- Message for `missing_input`: `"{label} needs {key} — connect a node that produces it first"`.

- [ ] **Step 1: Failing tests** with a small fake registry (fixture registering fake types mirroring the real shapes): one passing case and one failing case per code, including `test_missing_code_producer_rejected` (voiceover → render: issue `missing_input` on render mentioning `code`) and `test_unbounded_cycle_rejected` (render.error → voiceover → render where `error` is not a loop branch).
- [ ] **Step 2: Run** `uv run pytest tests/test_workflow_validator.py -v` — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — expect PASS.
- [ ] **Step 5: Commit** `feat(workflow): workflow validator`.

### Task 4: Scene node types

**Files:**
- Create: one module per type in `backend/app/workflow/nodes/`: `voiceover.py`, `spec_coder.py`, `math_check.py`, `raw_coder.py`, `render.py`, `fixer.py`, `fallback_coder.py`, `merge.py`, `vision_qa.py`, `accept_scene.py`, `fail_scene.py`
- Modify: `backend/app/agents/scene_graph.py` (prompt constants read via `prompt_override`), `backend/app/agents/vision_critic.py` (`critique_scene(..., frames_dir: Path | None = None)`: when given, extract frames there and keep them instead of a temp dir)
- Test: `backend/tests/test_workflow_scene_nodes.py`

**Interfaces:**
- Consumes: Task 1 overlay/prompt helpers, Task 2 `NodeType`, `register`.
- Produces: registered types below. Each wraps the existing function in `app/agents/scene_graph.py` unchanged; `run` returns that function's update.

| type | legacy_name | agent_label | wraps | requires | produces | branches / choose_branch on merged state | params (default, settings_key / prompt_key) |
|---|---|---|---|---|---|---|---|
| voiceover | tts | Voice Artist | `synth_tts` (skip → `{}` when disabled) | narration | audio_path, audio_duration, muted | next | enabled (true), voice ("autumn", `tts_voice`) |
| spec_coder | specgen | SpecCoder | `generate_spec` | narration, visual_description | spec_json, code, attempts | next | model (`coder_model`), system_prompt (None, prompt_key `spec_coder`) |
| math_check | mathcheck | Math Expert | `mathcheck` | spec_json | spec_json, code | next | enabled (true, `math_expert_enabled`) |
| raw_coder | codegen | SceneCoder | `generate_code` | narration | code, attempts | next | model (`coder_model`), system_prompt (prompt_key `coder`) |
| render | render | Renderer | `render_node` | code | video_path, error | `ok` if error is None; `gave_up` if visit ≥ max_attempts; `error_spec` if spec_json truthy and not fell_back; else `error` | max_attempts (5, int 1–10) — loop_limits {error: max_attempts, error_spec: max_attempts} |
| fixer | fix | Fixer | `fix_code` | code, error | code, attempts | next | model (`fixer_model`), system_prompt (prompt_key `fixer`) |
| fallback_coder | fallback_codegen | Fallback Coder | `fallback_codegen` | narration | code, fell_back | next | — |
| merge | merge | Editor | `merge_node` | video_path | video_path, duration_s | `ok` if video_path and error is None else `failed` | — |
| vision_qa | critique | Vision Critic | `critique_node` under overlay `vision_max_attempts=99, max_scene_retries=99` (router decides) | video_path | error, qa_issues, qa_warning | `pass` if error is None (includes fail-open skip); `gave_up` if visit ≥ max_attempts; else `reject` | enabled (true, `vision_critique`), max_attempts (3, int 1–6) — loop_limits {reject: max_attempts} |
| accept_scene | accept | Producer | `accept_node` | video_path | status | () terminal | — |
| fail_scene | fail | Producer | `fail_node` | — | status | () terminal | — |

- `artifacts()`: spec_coder → writes `runs/<graph_node_id>-<visit>.spec.json`; spec_coder/raw_coder/fixer/fallback_coder → `runs/<id>-<visit>.py`; render → `{"video": video_path}`; vision_qa → passes `frames_dir = ctx.workdir / "runs" / f"{id}-{visit}-frames"` into `critique_scene` (via a ContextVar read in `critique_node`, or by calling `critique_scene` directly — implementer's choice) and returns `{"frames": <dir>}`. `ctx.workdir` is the scene directory; create `runs/` as needed.

- [ ] **Step 1: Failing tests** — per router: table-driven `choose_branch` tests for render (4 branches), merge, vision_qa; `test_vision_qa_skip_takes_pass_branch` (merged `{"error": None, "qa_warning": "visual QA unavailable"}` → `pass`); `test_voiceover_disabled_returns_empty_update`; `test_spec_coder_model_param_reaches_settings` (monkeypatch `scene_graph.generate_spec` to capture `get_settings().coder_model` during `run`); `test_fixer_prompt_override_used` (monkeypatch `llm_with_retry` like `tests/test_example_memory.py:135` and assert the system message equals the override); `test_critique_scene_keeps_frames_when_dir_given` (monkeypatch `extract_frames` and the LLM call).
- [ ] **Step 2: Run** `uv run pytest tests/test_workflow_scene_nodes.py -v` — expect FAIL.
- [ ] **Step 3: Implement** node modules and the two agent edits.
- [ ] **Step 4: Run** new tests and `uv run pytest -q` — expect PASS.
- [ ] **Step 5: Commit** `feat(workflow): scene node types`.

### Task 5: Studio and project node types

**Files:**
- Create in `backend/app/workflow/nodes/`: `topic_input.py`, `researcher.py`, `writer.py`, `director.py`, `producer_review.py`, `storyboard_gate.py`, `for_each_scene.py`, `stitch.py`, `fail_project.py`
- Modify: `backend/app/agents/studio_graph.py` (prompt constants via `prompt_override`)
- Test: `backend/tests/test_workflow_studio_nodes.py`

**Interfaces:**
- Consumes: Tasks 1–2.
- Produces:

| type | scope / kind | legacy_name | agent_label | wraps | requires | produces | branches | params |
|---|---|---|---|---|---|---|---|---|
| topic_input | studio / graph | start | Studio | no-op (`{}`) | — | — | next | — |
| researcher | studio / graph | research | Researcher | `research_node` | topic | research_brief | next | enabled (true, `research_enabled`) |
| writer | studio / graph | write | Writer | `write_node` | topic | outline | next | model (`planner_model`), system_prompt (prompt_key `writer`) |
| director | studio / graph | direct | Director | `direct_node` | outline | storyboard, issues | next | model (`planner_model`), system_prompt (prompt_key `director`) |
| producer_review | studio / graph | review | Producer | `review_node`; update adds `revisions = ctx.visit` | storyboard | approved, issues, revisions | `approved` if approved or visit ≥ max_revisions + 1, else `revise` | max_revisions (2, int 0–5), model (`planner_model`), system_prompt (prompt_key `producer`) — loop_limits {revise: max_revisions} |
| storyboard_gate | project / orchestrated | storyboard | Studio | — | storyboard | — | next | auto_continue (false) |
| for_each_scene | project / orchestrated | — | Orchestrator | — | — | — | each, all_ready, some_failed | max_scenes (4, int 1–8, `max_scenes`), stop_on_failure (true) |
| stitch | project / orchestrated | stitch | Editor | — | — | — | () | — |
| fail_project | project / orchestrated | fail_project | Producer | — | — | — | () | — |

Orchestrated types raise `NotImplementedError` from `run`. `writer.artifacts()` returns `{}` (outline persistence is Task 8).

- [ ] **Step 1: Failing tests** — `test_producer_review_branches` (approved → `approved`; not approved visit 1 → `revise`; not approved visit 3 with max 2 → `approved`), `test_producer_review_sets_revisions_from_visit`, `test_researcher_disabled_via_param` (monkeypatch researcher call, assert not called), `test_writer_prompt_override_used`, `test_orchestrated_nodes_refuse_run`.
- [ ] **Step 2: Run** `uv run pytest tests/test_workflow_studio_nodes.py -v` — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** new tests and `uv run pytest -q` — expect PASS.
- [ ] **Step 5: Commit** `feat(workflow): studio and project node types`.

### Task 6: Compiler

**Files:**
- Create: `backend/app/workflow/compiler.py`
- Test: `backend/tests/test_workflow_compiler.py`

**Interfaces:**
- Consumes: Tasks 1–3 (validator used as a precondition), `SceneState` from `app.agents.scene_graph`, `StudioState` from `app.agents.studio_graph`.
- Produces:
  - `RunContext(BaseModel)`: `project_id: str | None`, `scene_id: str | None = None`, `workdir: Path | None = None`.
  - `compile_scope(wf: Workflow, scope: Literal["studio", "scene"], ctx: RunContext, recorder: RunRecorder | None = None, registry: Registry | None = None) -> CompiledStateGraph`. Raises `WorkflowInvalid(issues: list[ValidationIssue])` if `validate_workflow` returns issues.
  - `RECURSION_LIMIT = 60`; callers invoke with `config={"recursion_limit": RECURSION_LIMIT}`.
  - Run state = the scope's TypedDict plus `visits: dict[str, int]` and `branches: dict[str, str]` (total=False subclasses `StudioRunState`, `SceneRunState`).
- Behaviour:
  - LangGraph node names = workflow node ids. Studio scope: entry `topic_input`; an edge into `storyboard_gate` becomes `END`. Scene scope: entry = target of `for_each_scene.each`; terminal types (`branches == ()`) go to `END`.
  - Wrapper per node: `visit = visits.get(id, 0) + 1`; record `running` via recorder; inside `settings_overlay(**settings_overrides)` and `prompt_overrides(prompt_map)` call `run(state, params, ctx)`; `merged = {**state, **update}`; branch via `choose_branch` (skip for terminals); artifacts via `artifacts(merged, ctx)`; record `done` (or `skipped` if the node returned `{}` for a disabled node, or `failed` on exception, then re-raise); return `{**update, "visits": {..., id: visit}, "branches": {..., id: branch}}`.
  - Routing: single-branch `next` → `add_edge`; multi-branch → `add_conditional_edges(id, lambda s: s["branches"][id], {branch: target_or_END})`.
  - Recorder summary keys: `error`, `qa_issues`, `qa_warning`, `attempts`, `approved`, `issues` when present in the update (strings truncated to 2000 chars).

- [ ] **Step 1: Failing tests** with fake node types: `test_compiles_linear_scene_and_runs`, `test_router_loop_until_gave_up` (render-like router failing every time with max_attempts 2 → visits render=2 then `gave_up` → fail terminal), `test_duplicate_node_types_count_visits_separately`, `test_recorder_receives_running_then_done_with_branch`, `test_settings_overlay_active_during_run`, `test_invalid_workflow_raises_workflow_invalid`, `test_studio_scope_stops_at_storyboard_gate`.
- [ ] **Step 2: Run** `uv run pytest tests/test_workflow_compiler.py -v` — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — expect PASS.
- [ ] **Step 5: Commit** `feat(workflow): compile workflows to LangGraph`.

### Task 7: Persistence — migration 0004, models, repositories, default sync

**Files:**
- Create: `backend/app/db/migrations/versions/0004_workflows.py`, `backend/app/workflow/default_workflow.json`, `backend/app/workflow/store.py`
- Modify: `backend/app/db/models.py`, `backend/app/db/repositories.py`, `backend/app/main.py` (startup)
- Test: `backend/tests/test_workflow_store.py`

**Interfaces:**
- Consumes: Task 2 `Workflow`, `NodeRunRecord`.
- Produces:
  - Tables: `workflows(id TEXT PK, name TEXT, description TEXT, graph_json TEXT, is_default BOOL, builtin BOOL, builtin_version INT NULL, created_at, updated_at)`; `projects` + `workflow_id TEXT NULL FK`, `workflow_snapshot TEXT NULL`, `outline_json TEXT NULL`; `node_runs(id TEXT PK, project_id FK index, scene_id NULL index, graph_node_id, node_type, visit INT, status, branch NULL, started_at, finished_at NULL, summary_json TEXT, artifacts_json TEXT)`.
  - ORM classes `Workflow` (name `WorkflowRow` to avoid clashing with the pydantic `Workflow`) and `NodeRun`; repositories `workflow_repo` (`get`, `list`, `create(**f)`, `update(id, **f)`, `delete(id)`, `get_default() -> WorkflowRow`, `get_builtin() -> WorkflowRow | None`) and `node_run_repo` (`start(record: NodeRunRecord) -> str` id, `finish(run_id: str, record: NodeRunRecord) -> None`, `list_for_project(project_id) -> list[NodeRun]`, `close_running(reason: str) -> int`).
  - `store.py`: `BUILTIN_DEFAULT_PATH`; `load_default_workflow() -> Workflow` (parsed and validated; raises if invalid); `sync_builtin_default() -> WorkflowRow` (insert if missing; replace `graph_json` when the file's `version` > `builtin_version`; builtin row is `is_default` unless a user workflow holds the flag); `snapshot_for(project) -> Workflow` (project snapshot if set, else builtin default).
  - Startup (`main.startup`) calls `sync_builtin_default()` and `node_run_repo.close_running("interrupted")` after `init_db()`.
  - `default_workflow.json`: version 1; nodes `topic → researcher → writer → director → producer_review` (`approved` → `storyboard_gate`, `revise` → `director`); `storyboard_gate → for_each_scene` (`each` → `voiceover`, `all_ready` → `stitch`, `some_failed` → `fail_project`); scene group: `voiceover → spec_coder → math_check → render`; `render.ok → merge`, `render.error_spec → fallback_coder`, `render.error → fixer`, `render.gave_up → fail_scene`; `fallback_coder → render`; `fixer → render`; `merge.ok → vision_qa`, `merge.failed → fail_scene`; `vision_qa.pass → accept_scene`, `vision_qa.reject → fixer`, `vision_qa.gave_up → fail_scene`. Node ids equal the type names (`fixer`, `render`, …); positions laid out left-to-right in two rows.

- [ ] **Step 1: Failing tests** (use `isolated_storage`): `test_migration_0004_creates_tables_and_columns`, `test_default_workflow_file_is_valid`, `test_sync_inserts_then_upgrades_on_higher_version`, `test_snapshot_for_legacy_project_is_builtin_default`, `test_node_run_start_finish_roundtrip`, `test_startup_closes_running_node_runs`. Existing `tests/test_migrations.py` must pass unchanged (head moves to 0004).
- [ ] **Step 2: Run** `uv run pytest tests/test_workflow_store.py tests/test_migrations.py -v` — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — expect PASS, then `uv run pytest -q`.
- [ ] **Step 5: Commit** `feat(workflow): workflow and node-run persistence, built-in default sync`.

### Task 8: Services run the compiled workflow

**Files:**
- Modify: `backend/app/services/storyboard_service.py`, `backend/app/services/production_service.py`, `backend/app/main.py` (create accepts optional `workflow_id`; `ProjectCreate` gains `workflow_id: str | None = None`), `backend/app/schemas/__init__.py`, `backend/app/pipeline/events.py` (no API change)
- Modify: `backend/app/agents/scene_graph.py` (delete `build_scene_graph`, `SCENE_GRAPH`, `run_scene`; keep node functions, `after_*` functions, `SceneState`, `_as_result`), `backend/app/agents/studio_graph.py` (delete `build_studio_graph`, `STUDIO_GRAPH`, `run_studio`, `after_review`, `revise_node`)
- Create: `backend/app/workflow/runner.py`
- Modify tests: `backend/tests/test_reliability.py` (replace `test_scene_graph_contains_qa_failure_route` with `test_default_workflow_routes_qa_gave_up_to_fail_scene`; `after_critique` and `after_render` stay in `scene_graph.py` as plain functions, so their tests stay)
- Test: `backend/tests/test_workflow_runner.py`

**Interfaces:**
- Consumes: Tasks 4–7.
- Produces (`runner.py`):
  - `async run_studio_workflow(wf: Workflow, project_id: str, topic: str, audience_level: str, subject: str | None) -> tuple[Storyboard, dict | None]` (storyboard, outline).
  - `async run_scene_workflow(wf: Workflow, scene: Scene, *, context: str, project_topic: str, recent_specs: str, on_update: Callable[[dict], Awaitable[None]] | None) -> SceneResult` (same result shape as today's `run_scene`).
  - `db_recorder(project_id: str, scene_id: str | None) -> RunRecorder` writing `node_runs` via `node_run_repo`: a `running` record calls `start` and remembers the row id under `(graph_node_id, visit)`; the following `done`/`failed`/`skipped` record for the same key calls `finish`.
- Service changes:
  - `create_project` stores `workflow_id` (default builtin id) and `workflow_snapshot` (JSON of that workflow at creation).
  - `generate_storyboard` uses `run_studio_workflow` with the project's snapshot; persists `outline_json`; `max_scenes` from the `for_each_scene` node params.
  - `produce_scene` uses `run_scene_workflow`; its `on_update` maps the LangGraph node id → node type via the snapshot and publishes today's event with `node = legacy_name`, `agent = agent_label`, plus `graph_node_id`, `visit`, `branch` (from the update's `visits`/`branches`). `_workflow_message` keyed by legacy name, unchanged.
  - `_produce_sequential` honours `stop_on_failure` from the snapshot's `for_each_scene` params; failure path unchanged (`fail_project` = today's failed status).
  - `regenerate_scene` and `produce_project` take the workflow from `snapshot_for(project)`.

- [ ] **Step 1: Failing tests** — parity scenarios with every scene node function monkeypatched to stubs on the default workflow: `test_default_scene_happy_path_visits` (voiceover, spec_coder, math_check, render, merge, vision_qa, accept_scene), `test_default_scene_spec_failure_falls_back_once` (render fails first → fallback_coder → render ok), `test_default_scene_qa_reject_then_pass` (vision_qa reject → fixer → render → merge → vision_qa pass → accept), `test_default_scene_render_gives_up_after_5`, `test_default_studio_revises_twice_then_proceeds`, `test_events_keep_legacy_node_names_and_add_graph_node_id`, `test_project_creation_stores_snapshot`, `test_regenerate_legacy_project_uses_default_snapshot`, `test_node_runs_written_per_visit`.
- [ ] **Step 2: Run** `uv run pytest tests/test_workflow_runner.py -v` — expect FAIL.
- [ ] **Step 3: Implement**, delete the old builders, update the two affected tests in `test_reliability.py`.
- [ ] **Step 4: Run** `uv run pytest -q` — expect all PASS.
- [ ] **Step 5: Commit** `refactor: run pipeline from compiled default workflow; drop hard-coded graphs`.

### Task 9: Evaluation runner

**Files:**
- Create: `backend/app/workflow/evaluate.py`, `backend/scripts/topics_smoke.txt` (2 topics: "Why does a boat float on water", "What is a derivative")
- Test: `backend/tests/test_workflow_evaluate.py`

**Interfaces:**
- Consumes: Task 7 `workflow_repo`, `load_default_workflow`; Task 8 services (`create_project`, `generate_storyboard`, `produce_project`); `node_run_repo`.
- Produces: CLI `uv run python -m app.workflow.evaluate --workflow <path.json | workflow id | "default"> --topics <file> [--out <csv>] [--audience beginner]`; function `async evaluate(wf: Workflow, topics: list[str], out: Path, audience: str = "beginner") -> Path`.
- Behaviour: for each topic, sequentially: create a project with the given workflow (stored as a workflow row named `eval:<file stem>` when a path is given), run storyboard, run production, then write one CSV row per scene with columns exactly: `topic, project_id, scene_idx, scene_status, render_visits, fixer_visits, fallback_visits, qa_visits, qa_last_branch, qa_issues, seconds_total, seconds_by_node, final_video, project_status, error`. `seconds_by_node` is JSON `{graph_node_id: seconds}` summed from `node_runs`. A topic that fails still yields rows (scene_status `failed`/`pending`) and the run continues.

- [ ] **Step 1: Failing tests** — `test_evaluate_writes_csv_rows_per_scene` (monkeypatch the service calls to write fake scenes and node_runs into `isolated_storage`; assert header equals the column list above and visit counts come from node_runs), `test_evaluate_continues_after_failed_topic`, `test_cli_parses_args` (`--workflow default`).
- [ ] **Step 2: Run** `uv run pytest tests/test_workflow_evaluate.py -v` — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q` — expect all PASS.
- [ ] **Step 5: Commit** `feat(workflow): evaluation runner CLI`.

### Task 10: Live acceptance (manual, by the coordinator)

- [ ] Restart the backend; `uv run python scripts/check_models.py` shows the Groq keys OK.
- [ ] Through the existing UI at `http://localhost:3000`, create "Why does a boat float on water" and press Render; it reaches `ready` with a final video; `node_runs` has rows for every visited node.
- [ ] `uv run python -m app.workflow.evaluate --workflow default --topics scripts/topics_smoke.txt --out /tmp/eval-smoke.csv` produces rows for both topics.
- [ ] Record results in `PROJECT_STATUS.md` and commit `docs: phase 1 workflow refactor status`.

## Execution order and parallelism

- Wave 1 (parallel): Task 1, Task 2.
- Wave 2 (parallel): Task 3, Task 4, Task 5, Task 6 (all need only Tasks 1–2; Task 6 uses fake nodes), Task 7's migration/models/repositories (its `default_workflow.json` and `sync` steps need Tasks 3–5 to validate — finish those after Wave 2).
- Wave 3: Task 7 completion, then Task 8.
- Wave 4: Task 9, then Task 10.
Parallel agents work in the same worktree on disjoint files and do not commit; the coordinator runs the full suite and commits after each wave.
