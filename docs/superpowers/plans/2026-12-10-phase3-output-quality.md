# Phase 3a Output Quality Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make AniMind produce scenes that pass a measured layout gate and spec-grounded vision checks, by extending the spec vocabulary, adding a geometry probe and gate, repairing the spec instead of code, and comparing three workflows with the evaluation runner.

**Architecture:** A v2 spec schema and compile mode (v1 untouched) emit tagged Manim code; a dry-run probe measures every tagged object's real bounds at rest states; pure layout checks turn those into object-keyed defects; new nodes (`spec_coder_v2`, `layout_check`, `spec_repair`, `vision_checks`) are wired into a new built-in `Quality v2` workflow next to the unchanged `Default` and a new `Direct code` workflow.

**Tech Stack:** Python 3.13, Manim CE 0.21 (`--dry_run`), LangGraph, Pydantic v2, Pillow 11, pytest, `uv`.

**Spec:** `docs/superpowers/specs/2026-12-10-phase3-output-quality-design.md` (sections 5.1–5.8 are binding; 5.8 overrides earlier sections where they differ).

## Global Constraints

- Run from `backend/` with `uv run`; full suite `uv run pytest -q` must pass (305 tests before this plan).
- `compile_spec(spec)` with the default mode produces byte-identical output to before for v1 specs (golden test in Task 2).
- The built-in `Default` workflow (version 1) and every Phase 1 node type keep their current behaviour; Phase 3 adds node types, it does not change `spec_coder`, `render`, `fixer`, `vision_qa`.
- Safe content area: x ∈ [−6.75, 6.75], y ∈ [−2.5, 2.2]; clearance 0.2; min font size 20; min contrast 2.5:1; overlap ρ = area(A∩B)/min(area A, area B), warning > 0.15, blocking ≥ 0.5; empty-frame warning when content box covers < 25% of the safe area at the last rest state of a beat adding ≥ 2 objects.
- Blocking checks: overlap ρ ≥ 0.5, out_of_frame, coverage. Everything else is a warning.
- Exemptions: label vs its target; connector vs its from/to objects; group/container members vs their container/group; any object vs `title` is NOT exempt.
- Layout score = blocking × 10 + warnings. Vision score = failed items / total items.
- Default limits: `layout_check.max_attempts = 4`, `vision_checks.max_attempts = 2`, `render.max_attempts = 5` (existing).
- Spec repair uses the planner model (gpt-oss-120b) by default and never edits code text.
- No new third-party dependencies (Pillow is already installed).
- Tests never call real LLMs or TTS; Manim is called only in tests marked as renders (dry-run probe and one smoke render per primitive are allowed).

## Review Focus

1. A v1 spec stored on an old project must still compile and run unchanged after this plan → Task 2 (`test_v1_compile_is_byte_identical_for_fixture_specs`).
2. A spec repair that drops an object no defect named must be rejected, keeping the previous spec → Task 5 (`test_repair_rejects_unrequested_deletion`).
3. A probe on code that raises inside `construct` must return a clear error, not hang or crash the node → Task 3 (`test_probe_reports_construct_exception`).
4. A label sitting inside its target box, or an arrow touching both its endpoints, must not be flagged as overlap → Task 4 (`test_label_inside_target_not_flagged`, `test_connector_touching_endpoints_not_flagged`).
5. A vision model outage during `vision_checks` must accept the scene with a recorded warning, never fail it → Task 7 (`test_vision_checks_fail_open_on_outage`).

---

### Task 1: Render hang fix

**Files:**
- Modify: `backend/app/pipeline/renderer.py` (`render_manim`, around lines 621–633)
- Test: `backend/tests/test_render_hang.py`

**Interfaces:**
- Produces: `render_manim(code, work_dir, media_dir) -> tuple[bool, str, str | None]` unchanged signature; every wait on the child bounded: `communicate()` by 300 s (existing), post-kill `proc.wait()` by 10 s; if the child still has not been reaped, call `os.waitpid(proc.pid, os.WNOHANG)` and return `(False, "Manim render process did not report its exit", None)`.

- [ ] **Step 1: Failing test** `test_render_returns_when_child_exit_is_lost`: monkeypatch `asyncio.create_subprocess_exec` to return a fake process whose `communicate()` and `wait()` never complete; with the timeouts monkeypatched small (e.g. module constants `RENDER_TIMEOUT_S`, `REAP_TIMEOUT_S`), `render_manim` returns `(False, <message containing "did not report">, None)` within 2 s.
- [ ] **Step 2: Run** `uv run pytest tests/test_render_hang.py -v` — expect FAIL (hangs until pytest-timeout-free guard: wrap the call in `asyncio.wait_for(..., 5)` in the test so it fails rather than hangs).
- [ ] **Step 3: Implement** module constants `RENDER_TIMEOUT_S = 300`, `REAP_TIMEOUT_S = 10` and the bounded waits.
- [ ] **Step 4: Run** the test and `uv run pytest -q` — PASS.
- [ ] **Step 5: Commit** `fix(render): bound every wait on the manim child process`.

### Task 2: Spec v2 schema and compile modes

**Files:**
- Modify: `backend/app/schemas/spec.py` (add v2 models), `backend/app/pipeline/spec_compiler.py` (`compile_spec` gains `mode`; title tagging hook)
- Create: `backend/app/pipeline/spec_compiler_v2.py`
- Create: `backend/tests/fixtures/specs/` (3 v1 spec JSON fixtures copied from `backend/animind.db` scenes or written by hand) and `backend/tests/fixtures/specs/golden/*.py` (their current compiled output, generated BEFORE changing the compiler)
- Test: `backend/tests/test_spec_v2.py`

**Interfaces:**
- Produces (`schemas/spec.py`):
  - `SpecActionV2(SpecAction)` adds `width: float | None`, `height: float | None`, `fill: str | None`, `fill_opacity: float | None` (0–1), `points: list[list[float]] | None`, `children: list[str] | None`, `container: bool | None`, `from_anchor: str | None`, `to_anchor: str | None` (each `top|bottom|left|right|center`), `style: str | None` (`arrow|line|double`), `relation: str | None` (`inside|above|below|left|right`).
  - `SpecBeatV2(SpecBeat)` with `actions: list[SpecActionV2]`; `SceneSpecV2(SceneSpec)` with `beats: list[SpecBeatV2]`; `SceneSpecV2.validate_ids()` extends v1 checks: known ops add `add_group`; shape values add `rect`, `line`, `polyline`, `polygon`; `rect` needs width and height; `line`/`polyline`/`polygon` need ≥ 2/2/3 points; `add_group` children must be defined earlier; connector anchors and label relation values must be from the allowed sets; `fill_opacity` in [0, 1].
- Produces (`spec_compiler.py`): `compile_spec(spec, target_duration=None, mode: Literal["v1", "v1_tags", "v2"] = "v1") -> str`. `v1` = unchanged path. `v1_tags` = v1 path plus tag lines only (no position change). `v2` = `SpecCompilerV2(spec, target_duration).compile()`.
- Produces (`spec_compiler_v2.py`): `SpecCompilerV2(SpecCompiler)`:
  - **Tag contract** (also used by `v1_tags`): emits a module-level helper `_tag(m, spec_id, kind)` setting `m.spec_id`, `m.spec_kind` and returning `m`; after creating every spec object emits `_tag(<var>, "<id>", "<kind>")` with kind ∈ `shape|text|equation|label|connector|group|container|asset|axes|curve|bars|title`; at the start of each beat emits `self.spec_beat = <beat index>` (0-based). The title mobject is tagged id `title`, kind `title`.
  - New ops/fields per the design table §5.2: `rect` → `Rectangle(width=…, height=…)`; `line` → `Line`; `polyline` → `VMobject().set_points_as_corners`; `polygon` → `Polygon`; `points` are relative to the shape's `at`; `fill`/`fill_opacity` (default 0.85 when `fill` set) → `.set_fill(...)`; `add_group` → `VGroup(*children)`, `container: true` adds `SurroundingRectangle(group, buff=0.2, corner_radius=0.15)` tagged `<id>__box` kind `container`; `connect` with anchors → `always_redraw(lambda: Arrow(a.get_<anchor>(), b.get_<anchor>(), buff=0.05, …))` (`style` picks `Arrow`/`Line`/`DoubleArrow`); missing anchors default to the facing sides (existing `link` behaviour); `label` with `relation` → `inside`: `move_to(target)`; `above|below|left|right`: `next_to(target, UP|DOWN|LEFT|RIGHT, buff=0.2)`.
  - **Exact placement:** for v2, objects with `at` are placed at exactly `at`; sized shapes keep their `width`/`height`; no `_fit(..., fill=True)`, no `_find_free_position`, no `_keep_in_frame` clamping. Region placement without `at` resolves once to the region's centre (and the existing slot offset) and is then fixed.

- [ ] **Step 0: Freeze goldens** — before any code change, write `tests/fixtures/specs/*.json` (3 realistic v1 specs) and save `compile_spec(spec)` output for each to `golden/*.py`.
- [ ] **Step 1: Failing tests** — `test_v1_compile_is_byte_identical_for_fixture_specs`; `test_v1_tags_adds_only_tag_lines` (strip lines containing `_tag(` or `self.spec_beat` from `v1_tags` output → equals v1 output); `test_v2_validate_ids_rules` (one failing case per new rule, one passing spec); `test_v2_rect_fill_exact_placement` (compiled code contains `Rectangle(width=4.00, height=1.50` and `.set_fill(` and `.move_to([` with the given `at`, and no `_find_free_position`/`_keep_in_frame` for that object); `test_v2_connector_follows_objects` (code contains `always_redraw`); `test_v2_group_container_tagged`; `test_v2_primitives_smoke_render` (one tiny v2 spec using every new op renders with `render_manim` at `-ql`, marked `@pytest.mark.render`).
- [ ] **Step 2: Run** `uv run pytest tests/test_spec_v2.py -v` — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the new tests and `uv run pytest -q` — PASS.
- [ ] **Step 5: Commit** `feat(spec): v2 vocabulary, exact placement and object tags`.

### Task 3: Geometry probe

**Files:**
- Create: `backend/app/pipeline/geometry_probe.py`
- Test: `backend/tests/test_geometry_probe.py`

**Interfaces:**
- Consumes: the tag contract from Task 2 (attributes `spec_id`, `spec_kind` on mobjects; `self.spec_beat` on the scene). Tests write small hand-made tagged Manim scenes, so this task does not depend on Task 2's code.
- Produces:
  - `ObjBox(BaseModel)`: `id: str`, `kind: str | None`, `x0, y0, x1, y1: float`, `fill: str | None` (hex), `fill_opacity: float`, `stroke: str | None`, `stroke_opacity: float`, `font_size: float | None`, `parent: str | None` (spec id of the nearest tagged ancestor group), `visible: bool` (any opacity > 0.01, nonzero size).
  - `Snapshot(BaseModel)`: `beat: int`, `t: float` (scene time), `objects: list[ObjBox]`.
  - `ProbeResult(BaseModel)`: `snapshots: list[Snapshot]`, `tagged: bool`; `ProbeError(Exception)`.
  - `async probe_scene(code: str, work_dir: Path, timeout_s: float = 60) -> ProbeResult`: writes `probe_scene.py` = probe header + code into `work_dir`, runs `python -m manim render --dry_run -ql probe_scene.py VideoScene` (bounded waits, as Task 1), reads `probe.json`. The header monkeypatches `Scene.play` and `Scene.wait` to record a snapshot after each call and once at the end of `construct`; for untagged scenes (no mobject has `spec_id`), objects are recorded with ids `m<index>` over `self.mobjects` and `tagged=False`. Text font size comes from `Text.font_size` / `MathTex.font_size` where present.

- [ ] **Step 1: Failing tests** — `test_probe_measures_tagged_rect_bounds` (a tagged 4×2 Rectangle at (1,0) → box ≈ (−1,−1,3,1) within 0.05); `test_probe_records_rest_state_per_play_and_beat` (two beats, two plays → ≥ 2 snapshots with beats 0 and 1); `test_probe_untagged_scene_uses_indices`; `test_probe_reports_construct_exception` (code raising in `construct` → `ProbeError` with the exception text); `test_probe_text_font_size_recorded`. All marked `@pytest.mark.render` (they run Manim dry-run; each < 10 s).
- [ ] **Step 2: Run** `uv run pytest tests/test_geometry_probe.py -v` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS; then `uv run pytest -q`.
- [ ] **Step 5: Commit** `feat(layout): dry-run geometry probe`.

### Task 4: Layout checks

**Files:**
- Create: `backend/app/pipeline/layout_checks.py`
- Test: `backend/tests/test_layout_checks.py`

**Interfaces:**
- Consumes: Task 3's `ProbeResult`/`Snapshot`/`ObjBox` (import them; build fixtures in tests directly as pydantic objects), Task 2's `SceneSpecV2` (only for `relations_from_spec`; tests may construct `Relations` directly).
- Produces:
  - `Relations(BaseModel)`: `label_target: dict[str, str]`, `connector_ends: dict[str, tuple[str, str]]`, `group_children: dict[str, list[str]]`, `container_of: dict[str, str]` (container box id → group id), `beat_adds: dict[int, list[str]]`, `beat_removes: dict[int, list[str]]`.
  - `relations_from_spec(spec: SceneSpec) -> Relations` (works for v1 and v2 specs).
  - `Defect(BaseModel)`: `check: Literal["overlap", "out_of_frame", "clearance", "text_size", "contrast", "empty_frame", "coverage"]`, `severity: Literal["blocking", "warning"]`, `object_ids: list[str]`, `beat: int | None`, `detail: str`, `suggestion: dict | None` (absolute targets: `{"id": …, "at": [x, y]}` or `{"id": …, "width": w, "height": h}`).
  - `check_layout(probe: ProbeResult, relations: Relations) -> list[Defect]` using exactly the Global Constraints thresholds, severities and exemptions; one defect per (check, object pair/object, beat), deduplicated across rest states of the same beat; overlap suggestion moves the smaller object to the nearest free position inside the safe area; out-of-frame suggestion shifts it inside by the overflow plus 0.2.
  - `layout_score(defects: list[Defect]) -> int` = blocking × 10 + warnings.
  - `contrast_ratio(fg_hex: str, bg_hex: str) -> float` (WCAG relative luminance); background = fill of the topmost filled object under the text's centre, else `#1c1c1c`.

- [ ] **Step 1: Failing tests** — one must-flag and one must-pass fixture for every check: `test_overlap_blocking_and_warning_bands`, `test_label_inside_target_not_flagged`, `test_connector_touching_endpoints_not_flagged`, `test_group_member_vs_container_not_flagged`, `test_overlap_with_title_flagged`, `test_out_of_frame_flagged_with_suggestion`, `test_clearance_warning_for_text`, `test_text_size_warning`, `test_contrast_warning_dark_text_on_teal`, `test_empty_frame_warning`, `test_coverage_blocking_for_invisible_added_object`, `test_layout_score`, `test_relations_from_v1_and_v2_specs`.
- [ ] **Step 2: Run** `uv run pytest tests/test_layout_checks.py -v` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS; then `uv run pytest -q`.
- [ ] **Step 5: Commit** `feat(layout): deterministic layout checks with exemptions`.

### Task 5: Spec repair node and best-candidate rule

**Files:**
- Create: `backend/app/workflow/nodes/spec_repair.py`, `backend/app/prompts/spec_repair.py`
- Test: `backend/tests/test_spec_repair.py`

**Interfaces:**
- Consumes: Task 2 (`SceneSpecV2`, `compile_spec(..., mode="v2")`), Task 4 (`Defect`, `layout_score`), Task 7 (the `SceneRunState` keys and `_best.py` helpers).
- Produces node type `spec_repair` (scope scene, category "Scene", legacy_name `fix`, agent_label `Spec Repairer`): requires `spec_json`; produces `spec_json`, `code`, `spec_path`; branches `recheck`, `fallback`; params `model` (str, default None, settings_key `planner_model`), `system_prompt` (text, default None, prompt_key `spec_repair`).
  - Trigger detection: `layout_defects` non-empty → "layout"; else `qa_failures` non-empty → "vision"; else `error` set → "render".
  - Render trigger with `render_spec_repairs ≥ 1` → no LLM call; update `{"spec_path": False}`; branch `fallback`.
  - Otherwise: call the planner LLM via `structured_call` with `SceneSpecV2` as the schema; prompt = describe-then-instruct (restate each defect/failure/error with its object ids, then return the full revised spec, a `changes` list and a `preserve` list — the schema for the reply is `SpecRepair(BaseModel): spec: SceneSpecV2, changes: list[str], preserve: list[str]`); validate `validate_ids()`; on invalid output retry once with the issues; if still invalid, keep the current spec.
  - **Deletion guard:** a candidate that removes or renames an object id present in the current spec and not named in any defect/failure is rejected (keep the current spec, add `{"detail": "repair rejected: removed <ids>"}` to the summary).
  - Recompile with `compile_spec(spec, audio_duration, mode="v2")`; update clears `layout_defects` and `qa_failures`, sets `spec_path: True`, increments `render_spec_repairs` when trigger is "render", sets `repair_trigger`; branch `recheck`.
  - `artifacts()` writes `runs/<id>-<visit>.spec.json` and `.py` when `ctx.workdir` is set.

- [ ] **Step 1: Failing tests** (LLM stubbed by monkeypatching `structured_call` in the node module): `test_repair_layout_defects_returns_revised_spec_and_recheck`, `test_repair_vision_failures_uses_qa_failures`, `test_render_error_second_time_routes_fallback_without_llm`, `test_repair_rejects_unrequested_deletion`, `test_invalid_repair_retried_then_kept_current`.
- [ ] **Step 2: Run** `uv run pytest tests/test_spec_repair.py -v` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS; then `uv run pytest -q`.
- [ ] **Step 5: Commit** `feat(workflow): spec repair node with best-candidate rule`.

### Task 6: layout_check node

**Files:**
- Create: `backend/app/workflow/nodes/layout_check.py`
- Test: `backend/tests/test_layout_check_node.py`

**Interfaces:**
- Consumes: Task 3 `probe_scene`, Task 4 `check_layout`, `relations_from_spec`, `layout_score`, Task 7 `keep_best_layout`, `revert_to_best_layout`.
- Produces node type `layout_check` (scope scene, legacy_name `render`, agent_label `Layout Checker`): requires `code`, `spec_json`; produces `layout_defects`, `best_spec_json`, `best_layout_score`; branches `ok`, `defects`, `gave_up`; loop_limits `{"defects": "max_attempts"}`; params `max_attempts` (int, default 4, 1–8).
  - Run: probe the current `code` in `ctx.workdir / "runs" / f"{id}-{visit}"`; relations from `spec_json`; defects; record best via `keep_best_layout`. A `ProbeError` → one blocking defect `{"check": "coverage", "detail": "probe failed: <error>"}` (so repair sees it).
  - Branch: `ok` if no blocking defects; `gave_up` if visit ≥ max_attempts (then the update reverts to the best layout candidate via `revert_to_best_layout` and keeps its defects as warnings); else `defects`.
  - Summary (for node_runs and the CSV): `{"blocking": n, "warnings": m, "by_check": {check: count}}`.
  - `artifacts()` returns `{"probe": <probe.json>}`.

- [ ] **Step 1: Failing tests** (monkeypatch `probe_scene` to return fixture `ProbeResult`s): `test_layout_check_ok_when_no_blocking`, `test_layout_check_defects_branch_carries_defects`, `test_layout_check_gave_up_reverts_to_best`, `test_layout_check_probe_error_becomes_blocking_defect`, `test_layout_check_summary_counts`.
- [ ] **Step 2: Run** `uv run pytest tests/test_layout_check_node.py -v` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS; then `uv run pytest -q`.
- [ ] **Step 5: Commit** `feat(workflow): layout_check node`.

### Task 7: vision_checks node

**Files:**
- Create: `backend/app/pipeline/checklist.py`, `backend/app/workflow/nodes/vision_checks.py`, `backend/app/workflow/nodes/_best.py`
- Modify: `backend/app/agents/vision_critic.py` (add `check_items(...)`; leave `critique_scene` unchanged), `backend/app/workflow/compiler.py` (`SceneRunState` keys below)
- Test: `backend/tests/test_vision_checks.py`

**Interfaces:**
- Consumes: Task 2 `SceneSpecV2` and `compile_spec(..., mode="v2")` (v1 specs accepted too; `spec_json` may be None after a raw-code fallback → relevance items only).
- Produces state keys on `SceneRunState` (total=False): `layout_defects: list[dict]`, `qa_failures: list[dict]`, `best_spec_json: str | None`, `best_layout_score: int | None`, `best_video_path: str | None`, `best_qa_score: float | None`, `render_spec_repairs: int`, `repair_trigger: str | None`.
- Produces `app/workflow/nodes/_best.py`: `keep_best_layout(state, spec_json, score) -> dict` and `keep_best_render(state, video_path, qa_score) -> dict` (state update recording a new best only when strictly better than the stored one; first candidate always recorded), `revert_to_best_layout(state, audio_duration) -> dict` (restores `best_spec_json` and recompiles with `mode="v2"`) — used by Tasks 5 and 6.
- Produces (`checklist.py`):
  - `CheckItem(BaseModel)`: `id: str` (`c1`…), `text: str`, `object_ids: list[str]`, `kind: Literal["spec", "relevance"]`.
  - `build_checklist(spec: SceneSpec, narration: str, visual_description: str, max_items: int = 12) -> list[CheckItem]`: deterministic; spec items for filled/coloured shapes ("`water` is a light-blue filled rectangle"), connectors ("arrow `buoyancy` connects `hull` to …"), equations/text legibility; up to 2 relevance items built from the first sentence of `narration` and of `visual_description` ("The frames visually show: <sentence>").
  - `contact_sheet(frames: list[Path], out: Path, cols: int = 4, width: int = 1280) -> Path` (Pillow; 2×4 grid for 8 frames, numbered).
- Produces (`vision_critic.py`): `async check_items(video_path: str, items: list[CheckItem], frames_dir: Path | None = None) -> ChecksVerdict` where `ChecksVerdict(BaseModel)`: `results: list[ItemResult]` (`item_id`, `verdict: Literal["pass","fail","uncertain"]`, `evidence: str`), `skipped_reason: str | None`. Extracts 8 frames, builds one contact sheet, one VLM call (router model if usable, else the Groq fallback — reuse `_vision_llm`/`_vision_llm_fallback` availability logic), describe-then-judge prompt, JSON reply. Any outage/parse failure → `skipped_reason` set, `results` empty (fail-open).
- Produces node type `vision_checks` (scope scene, legacy_name `critique`, agent_label `Vision Checker`): requires `video_path`, `spec_json`; produces `qa_failures`, `qa_warning`, `qa_issues`, `best_video_path`, `best_qa_score`; branches `pass`, `fail`, `gave_up`; loop_limits `{"fail": "max_attempts"}`; params `enabled` (bool, default None, settings_key `vision_critique`), `max_attempts` (int, default 2, 1–5).
  - `fail` iff at least one item verdict is `fail` and visit < max_attempts; `gave_up` iff failures remain at visit ≥ max_attempts (update restores `best_video_path` as `video_path`); else `pass`. `uncertain` never fails. Skip/outage → `pass` with `qa_warning`.
  - `qa_failures` = failed items as `{"item_id", "text", "object_ids", "evidence"}`; `qa_issues` = their texts (keeps the Phase 1 event detail working).

- [ ] **Step 1: Failing tests** (VLM stubbed): `test_keep_best_layout_only_when_strictly_better`, `test_keep_best_render_only_when_strictly_better`, `test_revert_to_best_layout`, `test_build_checklist_items_from_v2_spec`, `test_build_checklist_relevance_only_without_spec`, `test_build_checklist_caps_items_and_relevance`, `test_contact_sheet_grid_size`, `test_vision_checks_fail_routes_with_failures`, `test_vision_checks_uncertain_does_not_fail`, `test_vision_checks_gave_up_restores_best_video`, `test_vision_checks_fail_open_on_outage`.
- [ ] **Step 2: Run** `uv run pytest tests/test_vision_checks.py -v` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS; then `uv run pytest -q`.
- [ ] **Step 5: Commit** `feat(workflow): spec-grounded vision checks`.

### Task 8: spec_coder_v2 node and prompt

**Files:**
- Create: `backend/app/workflow/nodes/spec_coder_v2.py`, `backend/app/prompts/spec_coder_v2.py`
- Modify: `backend/app/agents/scene_graph.py` (factor the body of `generate_spec` into `generate_spec_with(state, schema, system_prompt, mode)` so v1 calls it with `SceneSpec`, `SPEC_CODER_SYSTEM_PROMPT`, `"v1"` and behaviour stays identical; v2 calls it with `SceneSpecV2`, the v2 prompt and `"v2"`)
- Test: `backend/tests/test_spec_coder_v2.py`

**Interfaces:**
- Consumes: Task 2.
- Produces node type `spec_coder_v2` (scope scene, legacy_name `specgen`, agent_label `SpecCoder v2`): same requires/produces as `spec_coder` plus `spec_path`; params `model` (settings_key `coder_model`), `system_prompt` (prompt_key `spec_coder_v2`). `run` returns `generate_spec_with(...)`'s update plus `spec_path: True` and `best_spec_json: None`.
- The v2 prompt = the v1 prompt's rules + the v2 vocabulary table (design §5.2) + two GOOD/BAD examples: filled water tank with a hull rect and an arrow bound `from: hull, from_anchor: bottom`; a labelled force diagram using `relation`. It states: prefer `rect` with explicit `width`/`height` and `fill` for physical objects; every arrow that refers to an object must use `connect` with anchors; labels use `relation`.

- [ ] **Step 1: Failing tests** — `test_v1_generate_spec_unchanged` (with `structured_call` stubbed, v1 path's messages and returned code equal the pre-refactor behaviour: capture system prompt and schema); `test_spec_coder_v2_uses_v2_schema_prompt_and_mode`; `test_spec_coder_v2_sets_spec_path`; `test_v2_prompt_mentions_rect_fill_connect_relation`.
- [ ] **Step 2: Run** `uv run pytest tests/test_spec_coder_v2.py -v` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS; then `uv run pytest -q`.
- [ ] **Step 5: Commit** `feat(workflow): spec_coder_v2 node and prompt`.

### Task 9: Built-in workflows Quality v2 and Direct code

**Files:**
- Create: `backend/app/workflow/builtin/quality_v2.json`, `backend/app/workflow/builtin/direct_code.json`
- Modify: `backend/app/workflow/store.py` (sync every built-in file, keyed by workflow `name`; `Default` stays the default row), `backend/app/workflow/evaluate.py` (`--workflow` accepts a built-in name)
- Test: `backend/tests/test_builtin_workflows.py`

**Interfaces:**
- Consumes: all node types from Tasks 5–8 and Phase 1.
- Produces:
  - `quality_v2.json` (`name: "Quality v2"`, version 1): studio part identical to `default_workflow.json`; scene group: `voiceover → spec_coder_v2 → math_check → layout_check`; `layout_check.ok → render`, `layout_check.defects → spec_repair`, `layout_check.gave_up → render`; `spec_repair.recheck → layout_check`, `spec_repair.fallback → fallback_coder`; `render.ok → merge`, `render.error_spec → spec_repair`, `render.error → fixer`, `render.gave_up → fail_scene`; `fallback_coder → render`; `fixer → render`; `merge.ok → vision_checks`, `merge.failed → fail_scene`; `vision_checks.pass → accept_scene`, `vision_checks.fail → spec_repair`, `vision_checks.gave_up → accept_scene`.
  - `direct_code.json` (`name: "Direct code"`): studio identical; scene group `voiceover → raw_coder → render`; `render.ok → merge`, `render.error → fixer`, `render.error_spec → fixer`, `render.gave_up → fail_scene`; `fixer → render`; `merge.ok → vision_qa`, `merge.failed → fail_scene`; `vision_qa.pass → accept_scene`, `vision_qa.reject → fixer`, `vision_qa.gave_up → fail_scene`.
  - `store.sync_builtin_workflows() -> list[WorkflowRow]` (replaces the single-file sync at startup; `sync_builtin_default()` remains as a thin wrapper returning the `Default` row).
- [ ] **Step 1: Failing tests** — `test_quality_v2_validates`, `test_direct_code_validates`, `test_sync_inserts_all_builtins_default_unchanged`, `test_quality_v2_layout_defect_route` (stub every node function; first `layout_check` → defects, `spec_repair` → recheck, second `layout_check` → ok, render ok, merge ok, vision_checks pass → accept; assert visit order), `test_quality_v2_vision_fail_route` (vision fail → spec_repair → layout_check → render → merge → vision pass), `test_quality_v2_second_render_error_goes_fallback`, `test_evaluate_accepts_builtin_name`.
- [ ] **Step 2: Run** `uv run pytest tests/test_builtin_workflows.py -v` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS; then `uv run pytest -q`.
- [ ] **Step 5: Commit** `feat(workflow): Quality v2 and Direct code built-in workflows`.

### Task 10: Evaluation additions

**Files:**
- Modify: `backend/app/workflow/evaluate.py`
- Create: `backend/scripts/topics_eval10.txt`, `backend/scripts/eval_summary.py`
- Test: `backend/tests/test_eval_phase3.py`

**Interfaces:**
- Consumes: Task 2 (`compile_spec(..., mode="v1_tags")`, `SceneSpec`/`SceneSpecV2` parsing), Task 3 (`probe_scene`), Task 4 (`check_layout`, `relations_from_spec`, `layout_score`).
- Produces:
  - New CSV columns appended after the existing ones, exactly: `scene_pass, produced_video, layout_checks, spec_repairs, vision_check_fails, final_blocking_defects, final_warnings, final_layout_score`.
  - `scene_pass` = scene status `ready` and no node_run in that scene with branch `gave_up`; `produced_video` = scene status `ready`.
  - Offline probe after each project for every `ready` scene: if `spec_json` parses as `SceneSpecV2` with any v2-only field → use the stored `manim_code`; else recompile with `mode="v1_tags"`; scenes without spec (raw code) → probe the stored `manim_code` untagged with empty `Relations`. Fill `final_*` from `check_layout` on that probe.
  - CLI flag `--scene-timeout <seconds>` (default 900): a scene's production is cancelled after the timeout and recorded as `failed` with error `scene timeout`.
  - `scripts/topics_eval10.txt`: exactly 10 lines — Why does a boat float on water; What is a derivative; How does a lever multiply force; Why is the sky blue; How does binary search work; What is photosynthesis; How do vaccines train the immune system; What is the Pythagorean theorem; How does a transformer turn electricity voltage up or down; What happens in a chemical equilibrium.
  - `scripts/eval_summary.py <csv>...` prints one markdown table: workflow (from project snapshot name, via `--label` per CSV), topics, scenes, scene pass rate, produced-video rate, mean renders/scene, mean final blocking defects/scene, mean final warnings/scene, mean vision-check fails/scene, mean seconds/scene.
- [ ] **Step 1: Failing tests** — `test_new_columns_appended_in_order`, `test_scene_pass_false_when_any_gave_up`, `test_offline_probe_uses_v1_tags_for_v1_specs` (monkeypatch `probe_scene` and `check_layout`; assert mode), `test_offline_probe_untagged_for_raw_code`, `test_scene_timeout_marks_failed`, `test_eval_summary_table`.
- [ ] **Step 2: Run** `uv run pytest tests/test_eval_phase3.py -v` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS; then `uv run pytest -q`.
- [ ] **Step 5: Commit** `feat(eval): layout metrics, scene pass, timeouts and summary`.

### Task 11: Live acceptance (coordinator)

- [ ] Restart the backend; create "Why does a boat float on water" with workflow `Quality v2` via `POST /api/projects` (`workflow_id` of the `Quality v2` row); produce; the final video exists and the scene's last `layout_check` node run has `blocking: 0`. Record node visit counts.
- [ ] Run `uv run python -m app.workflow.evaluate --workflow "<name>" --topics scripts/topics_eval10.txt --out docs/results/eval-<name>.csv` for `Direct code`, `Default`, `Quality v2` (resume per topic if rate-limited); then `uv run python scripts/eval_summary.py ... > docs/results/phase3a-summary.md`.
- [ ] Commit results `docs: phase 3a evaluation results`.

## Execution order and parallelism (3 agents at a time)

- Wave 1: Task 2, Task 3, Task 4 (Task 3 and 4 code against the tag contract and models defined here; they do not import Task 2 code except Task 4's `relations_from_spec`, which may land after Task 2 — its tests construct `Relations` directly).
- Wave 2: Task 1, Task 7, Task 8.
- Wave 3: Task 5, Task 6, Task 10 (Tasks 5 and 6 consume Task 7's `_best.py` and state keys).
- Wave 4: Task 9.
- Wave 5: Task 11 (coordinator).
Parallel agents edit disjoint files and do not commit; the coordinator commits each task, then reviews it.
