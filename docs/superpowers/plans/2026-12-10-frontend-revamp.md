# Frontend Revamp (Phase 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the stock frontend with the "edit suite" design: a live pipeline graph with takes on the project page, a ComfyUI-style studio (workflow) editor, a results comparison page, and the backend endpoints they need.

**Architecture:** Backend gains workflow CRUD, node-type, validation, run-history, artifact and results endpoints (FastAPI, existing repositories). The Next.js frontend gets a token-based theme, React Flow + React Flow UI node components, a pure graph-model library (workflow → nodes/edges, layout, run state) with unit tests, and four redesigned screens.

**Tech Stack:** FastAPI, SQLAlchemy/Alembic (backend); Next.js 15, React 19, Tailwind 4, shadcn, `@xyflow/react` 12, React Flow UI (shadcn registry), `@dagrejs/dagre`, `next/font` Archivo + JetBrains Mono (frontend); tests: pytest, `node --test` (`npm test`), `npm run typecheck`, `npm run lint`.

**Spec:** `docs/superpowers/specs/2026-12-10-frontend-revamp-design.md` (UI, tokens, endpoints) and `docs/superpowers/specs/2026-12-10-workflow-editor-design.md` §5.7–5.8.

## Global Constraints

- Backend work happens in `/home/kumar-anubhav/orca/workspaces/animind/puffin/backend` on the current branch; `uv run pytest -q` must stay green.
- Frontend work happens in `/home/kumar-anubhav/Documents/Projects/animind/frontend` on a new branch `revamp-edit-suite`; `npm test`, `npm run typecheck`, `npm run lint` must pass after every task.
- Colour tokens exactly: `paper #EDF0F2`, `ink #1E2A33`, `rule #C9D1D7`, `monitor #1C1C1C`, `signal #2F86B8`, `take #D9922E`, `pass #3E8E63`, `fail #C4473F`; dark theme `paper #20262B`, `ink #E3E8EC`, `rule #36414A` (monitor and status colours unchanged).
- Type: Archivo (variable width) for all UI; JetBrains Mono only in code panels; scale 13/15/16/20/28/44 px; sentence case; no uppercase eyebrow labels.
- Status is never colour-only (icon or text alongside). `prefers-reduced-motion` disables the take animation and running pulse.
- Videos and frames always render on `monitor` at 16:9, `object-fit: contain`.
- Existing behaviour stays: create project, storyboard, edit narration, regenerate scene, produce, SSE progress, download.
- User-facing words: "studio" for workflow, "take" for a node visit, "Make it" / "Make the video", "Rearrange the studio", "Compare studios".

## Review Focus

1. A project created before Phase 1 (no snapshot, no node runs) must open with the default studio's graph in an all-idle state, not crash → Task F3 (`graphModel legacy project without runs renders idle`).
2. Saving a workflow with validation issues must be refused by the server even if the client skips Check → Task B2 (`test_put_invalid_workflow_rejected`).
3. An artifact URL with `..` or an absolute path must be refused → Task B3 (`test_artifact_path_traversal_rejected`).
4. A regenerated scene's new takes must not merge with the previous run's takes in the inspector → Task B1 (`test_regenerate_starts_new_run_id`) and F2 (`groups takes by run_id, latest run shown by default`).
5. Editing a built-in studio must be impossible from the UI and the API → B2 (`test_put_builtin_rejected`) and F6 (`built-in opens read-only with Duplicate to edit`).

---

### Task B1: Param validation, default uniqueness, run ids

**Files:** Modify `backend/app/workflow/validator.py`, `backend/app/workflow/types.py` (`resolve_params` errors name the param), `backend/app/db/models.py`, `backend/app/db/repositories.py`, `backend/app/workflow/runner.py`; create `backend/app/db/migrations/versions/0005_run_ids.py`; test `backend/tests/test_phase2_backend_core.py`.

**Interfaces:**
- Produces: validator issue code `bad_param` (message names node label and param) for unknown params, wrong types (`bool` must be a JSON bool, `int` an integer, `select` in options), out-of-range ints (reported, not clamped, at validation time).
- Produces: migration 0005 adds `node_runs.run_id TEXT NULL` (index) and a partial unique index on `workflows(is_default)` where `is_default = 1`; `workflow_repo.set_default(id)` clears others in one transaction.
- Produces: every `run_scene_workflow` / `run_studio_workflow` call generates a `run_id` (uuid hex) stored on each node run; `node_run_repo.list_for_project(project_id)` returns runs with `run_id`.
- [ ] Step 1: failing tests `test_bad_param_types_and_ranges`, `test_unknown_param_rejected`, `test_set_default_keeps_exactly_one`, `test_regenerate_starts_new_run_id`.
- [ ] Step 2: run `uv run pytest tests/test_phase2_backend_core.py -v` — FAIL.
- [ ] Step 3: implement.
- [ ] Step 4: run it and `uv run pytest -q` — PASS.
- [ ] Step 5: commit `feat(api): param validation, single default, run ids`.

### Task B2: Workflow and node-type endpoints

**Files:** Create `backend/app/api/workflows.py` (APIRouter included from `app/main.py`); modify `backend/app/main.py`, `backend/app/schemas/__init__.py`; test `backend/tests/test_api_workflows.py`.

**Interfaces:** the routes in design §4 rows 1–5 with these shapes:
- `GET /api/node-types` → `list[NodeTypeOut]` = each type's `describe()` plus `legacy_name`, `agent_label`.
- `WorkflowOut`: `id, name, description, builtin, is_default, version, graph: Workflow (JSON), node_count, updated_at`.
- `POST /api/workflows` body `{name, description?, graph?, duplicate_of?}` → 201 `WorkflowOut`; blank create uses a copy of the default graph.
- `PUT /api/workflows/{id}` body `{name?, description?, graph}` → validates; issues → 422 `{"issues": [ValidationIssue]}`; built-in → 409.
- `DELETE` → 204; default or built-in → 409.
- `PUT /api/workflows/{id}/default` → 200 `WorkflowOut`.
- `POST /api/workflows/validate` body `{graph}` → `{"issues": [...]}` (always 200).
- [ ] Step 1: failing tests `test_node_types_listed_with_params`, `test_create_blank_and_duplicate`, `test_put_valid_workflow_saved`, `test_put_invalid_workflow_rejected`, `test_put_builtin_rejected`, `test_delete_rules`, `test_set_default_endpoint`, `test_validate_endpoint_returns_issues`.
- [ ] Step 2–4: red, implement, green (`uv run pytest -q`).
- [ ] Step 5: commit `feat(api): workflow CRUD, node types, validation endpoints`.

### Task B3: Run history, artifacts, results endpoints

**Files:** Create `backend/app/api/runs.py`; modify `backend/app/main.py`; test `backend/tests/test_api_runs.py`.

**Interfaces:**
- `GET /api/projects/{id}/workflow` → `{workflow: Workflow, runs: list[NodeRunOut]}`; `NodeRunOut`: `id, run_id, graph_node_id, node_type, scene_id, scene_idx, visit, status, branch, started_at, finished_at, seconds, summary (dict), artifacts (dict name → URL under /api/artifacts/)`. Legacy project → default snapshot and `runs: []`.
- `GET /api/artifacts/{path:path}` → file under the media root; resolved path must stay inside the media root (else 404); content types: mp4, json, py (text/plain), png/jpg; directories (frames) → JSON list of file URLs.
- `GET /api/results` → `list[WorkflowResult]`: `workflow_id, name, projects, scenes, videos_made, scene_pass_rate, mean_takes_per_scene, layout_defects_per_scene, vision_check_fails_per_scene, minutes_per_scene` using the evaluation runner's definitions (scene pass = ready and no `gave_up` branch in the scene's latest run).
- [ ] Step 1: failing tests `test_project_workflow_with_runs`, `test_legacy_project_workflow_empty_runs`, `test_artifact_served`, `test_artifact_path_traversal_rejected`, `test_results_aggregates_by_workflow`.
- [ ] Step 2–4: red, implement, green.
- [ ] Step 5: commit `feat(api): run history, artifacts and results endpoints`.

### Task F1: Theme, fonts, shell

**Files (frontend):** Modify `src/app/globals.css` (tokens mapped onto shadcn variables: background ← paper, foreground ← ink, border ← rule, primary ← signal, plus `--take`, `--pass`, `--fail`, `--monitor`; 24 px grid utility `bg-drafting`), `src/app/layout.tsx` (next/font Archivo with `wdth` axis + JetBrains Mono), `src/components/app-sidebar.tsx` (rail: New explainer, Projects with 16:9 thumbnails, Studios, Results; theme toggle), `src/components/page-header.tsx`, `src/components/status-badge.tsx` (icon + text per status).
- [ ] Step 1: create branch `revamp-edit-suite`.
- [ ] Step 2: failing test `src/lib/theme.test.ts` asserting the token map exported from `src/lib/theme.ts` (`TOKENS.light.paper === "#EDF0F2"` … all eight + dark overrides).
- [ ] Step 3: implement `src/lib/theme.ts` (exports `TOKENS`, `statusStyle(status) -> {label, icon, tone}`) and the CSS/layout changes.
- [ ] Step 4: `npm test && npm run typecheck && npm run lint` — PASS; screenshot home and project pages in light and dark for the review package.
- [ ] Step 5: commit `feat(ui): edit-suite theme, type and shell`.

### Task F2: Graph model library

**Files:** Create `src/lib/workflow-types.ts` (TS mirrors of `Workflow`, `WorkflowNode`, `WorkflowEdge`, `NodeTypeOut`, `NodeRunOut`, `ValidationIssue`, `WorkflowOut`, `WorkflowResult`), `src/lib/graph-model.ts`, `src/lib/graph-model.test.ts`; add deps `@xyflow/react`, `@dagrejs/dagre`.

**Interfaces:**
- `toFlow(wf: Workflow, types: NodeTypeOut[]) -> {nodes: FlowNode[], edges: FlowEdge[]}`: one React Flow node per workflow node (`type: "studioNode"`, data: label, category, branches, params), the scene group as a parent `group` node containing scene-scope nodes (`parentId`, `extent: "parent"`), edges with `sourceHandle = source_branch`, loop edges (branch in the source type's `loop_limits`) flagged `data.loop = true`.
- `layoutIfMissing(nodes, edges) -> nodes`: dagre LR layout when every position is (0,0); otherwise unchanged.
- `fromFlow(nodes, edges, base: Workflow) -> Workflow` (inverse; positions written back).
- `runState(runs: NodeRunOut[], sceneId: string | null, runId?: string) -> Record<graph_node_id, {status, takes, lastBranch, seconds}>`: latest run per scope by default; takes = count of visits.
- `liveState(prev, event: WorkflowEvent) -> state` folds SSE workflow events (`graph_node_id`, `visit`, `branch`) into the same shape.
- [ ] Step 1: failing tests: `toFlow builds group and loop edges`, `fromFlow round-trips the default workflow`, `layoutIfMissing positions all-zero graphs only`, `runState counts takes and picks latest run`, `groups takes by run_id, latest run shown by default`, `liveState marks running then done`, `graphModel legacy project without runs renders idle` (fixtures: copy of backend `default_workflow.json` and `builtin/quality_v2.json` into `src/lib/__fixtures__/`).
- [ ] Step 2–4: red, implement, green (`npm test`, typecheck, lint).
- [ ] Step 5: commit `feat(ui): workflow graph model`.

### Task F3: Pipeline graph and inspector components

**Files:** Add React Flow UI components via `npx shadcn@latest add` from `https://ui.reactflow.dev/` (base-node, node-header, node-status-indicator, labeled-handle, labeled-group-node, button-edge, zoom-slider); create `src/components/graph/studio-node.tsx`, `src/components/graph/take-edge.tsx`, `src/components/graph/pipeline-graph.tsx` (props `{workflow, types, state, editable: false, onSelect}`), `src/components/graph/inspector.tsx` (takes list per node; artifact viewers: JSON/code in a mono panel, defect list, check results with pass/fail/uncertain, frames grid on monitor, video on monitor).
- Node visual: condensed title, agent label, status ring (`node-status-indicator`), takes badge "take n" in `take` when n > 1; loop edges dashed `take` amber, animated once when a new take starts (disabled under reduced motion).
- [ ] Step 1: failing tests for pure helpers extracted to `src/lib/inspector-logic.ts`: `takeRows sorts by visit and formats seconds`, `artifactKind detects video/json/code/frames`, `defectsByObject groups layout defects`.
- [ ] Step 2–4: red, implement, green; screenshot the graph with fixture state (idle, running, take 3, failed).
- [ ] Step 5: commit `feat(ui): pipeline graph and take inspector`.

### Task F4: Project page — edit suite

**Files:** Modify `src/app/project/[id]/page.tsx`, `src/hooks/use-project.ts` (also fetch `/api/projects/{id}/workflow` and `/api/node-types`; fold SSE via `liveState`), `src/components/project/*` (storyboard panel replaces accordion; final-video card becomes the monitor; tabs become Graph | Log | Details); `src/lib/api.ts` (new endpoints).
- [ ] Step 1: failing tests in `src/lib/project-logic.test.ts`: `monitorSource prefers final video, else latest scene take video`, `storyboardRows show take counts from run state`.
- [ ] Step 2–4: red, implement, green; screenshots of a ready project and a project mid-run (use the backend live).
- [ ] Step 5: commit `feat(ui): edit-suite project page`.

### Task F5: Home slate

**Files:** Modify `src/app/page.tsx`, `src/hooks/use-projects.ts`; `src/lib/api.ts` (`createProject` accepts `workflowId`).
- [ ] Step 1: failing test `defaultStudio picks the is_default workflow, else first built-in`.
- [ ] Step 2–4: red, implement (question as the hero input, audience + studio pickers, recent takes as 16:9 thumbnails), green; screenshots desktop and 375 px.
- [ ] Step 5: commit `feat(ui): home slate with studio picker`.

### Task F6: Studios list and editor

**Files:** Create `src/app/studios/page.tsx`, `src/app/studios/[id]/page.tsx`, `src/components/editor/palette.tsx`, `src/components/editor/param-form.tsx`, `src/components/editor/issues-panel.tsx`, `src/hooks/use-workflow-editor.ts`, `src/lib/editor-logic.ts`, `src/lib/editor-logic.test.ts`.
- Editor uses `PipelineGraph` with `editable: true` (drag from palette, connect handles, delete), right inspector = `ParamForm` from `NodeTypeOut.params`, top line: name, Check, Save, "Make a video with this studio".
- [ ] Step 1: failing tests: `paramField maps bool/int/select/text/str to inputs with min/max`, `connect allows one edge per branch`, `issuesByElement maps issues to node/edge ids`, `built-in opens read-only with Duplicate to edit`, `dropNode assigns unique ids and scene parent inside group`.
- [ ] Step 2–4: red, implement, green; keyboard check (tab to node, Delete removes, Escape deselects); screenshots.
- [ ] Step 5: commit `feat(ui): studios list and workflow editor`.

### Task F7: Results page

**Files:** Create `src/app/results/page.tsx`, `src/components/results/metric-bars.tsx`, `src/lib/results-logic.ts`, `src/lib/results-logic.test.ts`.
- [ ] Step 1: failing tests `metricRows formats rates and per-scene means`, `bars scale to the max per metric`.
- [ ] Step 2–4: red, implement (table + one SVG bar group per metric, values printed), green; screenshot.
- [ ] Step 5: commit `feat(ui): compare studios results page`.

### Task F8: Acceptance (coordinator)

- [ ] Run backend and frontend; walk: home → make a video with `Quality v2` → watch graph takes live → open inspector artifacts → studios: duplicate `Quality v2`, change `layout_check.max_attempts`, Check, Save → results page shows all three studios.
- [ ] Accessibility pass (keyboard, focus, contrast, reduced motion) with the `chrome-devtools-mcp:a11y-debugging` skill; fix findings in one fix task.
- [ ] Screenshots of every screen (light, dark) into `docs/results/ui/`.

## Execution order and parallelism (3 agents at a time)

Starts after Phase 3a Wave 3 finishes (Phase 3 agents hold the 3 slots until then), unless the user asks to interleave.
- Wave A: B1, F1, F2.
- Wave B: B2, B3 (after B1), F3 (after F2).
- Wave C: F4 (after F3, B3), F5 (after F1, B2), F7 (after B3).
- Wave D: F6 (after F3, B2).
- Wave E: F8.
