# AniMind Workflow Editor — Design

Date: 2026-12-10 · Status: draft for approval · Owner: Kumar Anubhav

## 1. Intent and why

AniMind turns a topic into a narrated Manim explainer through a pipeline of AI
agents with loops (storyboard review, render-and-repair, visual QA). Today that
pipeline is hard-coded in two LangGraph graphs plus Python glue, and the UI shows
it only as a stepper and a log.

We are building a **ComfyUI-style node editor**: users see the whole pipeline as
nodes and wires, can rearrange it (add, remove, rewire, reconfigure nodes), save
it as a named workflow, run it on a topic, and watch every node light up live —
including loops with their retry counts.

Why:

1. **Minor-project presentation.** The examiner should *see* the agent system
   working, not read about it. A live graph with animated loops is the strongest
   demo of a multi-agent pipeline.
2. **Research.** The proposed research compares pipeline variants (e.g. vision QA
   vs. geometry check, old vs. new SpecCoder). A saved workflow per run makes each
   variant a reproducible, inspectable artifact (review Gap 7: reproducibility).
3. **Next step.** The planned SpecCoder/compiler quality fix will ship as a new
   node type that can be swapped in the editor side-by-side with the old one.

**Order (decided 2026-12-10): refactor first.** The user wants the code
restructured before anything else, so that output quality can be optimized
easily later: every step should be a self-contained, swappable, configurable
unit whose effect on the output can be measured on its own. The editor UI and
the quality work build on that refactor (see §8 Phases).

Success looks like: in the final review, the user opens the editor, shows the
default workflow, swaps or reconfigures a node, runs a topic, and the canvas shows
each step executing, retries looping, and the final video at the end.

## 2. Goals, non-goals, anti-goals

Goals
- G1. Full editor: drag node types from a palette, connect, delete, configure
  parameters in an inspector, save/load/duplicate named workflows.
- G2. The backend runs **whatever valid graph the user saved**, by compiling it
  to LangGraph at run time.
- G3. A **default workflow** reproduces today's pipeline behaviour exactly; new
  projects use it unless another workflow is chosen.
- G4. Live run view: node states (idle / running / done / failed / skipped),
  animated active edges, loop counters (e.g. "Render ×3", "Revision 2/2"), click a
  node to see its inputs and outputs (outline, storyboard, spec, code, render
  error, QA verdict, frames, video).
- G5. Validation before save/run, with errors shown on the offending node/edge.
- G6. Built from ready-made components: React Flow (`@xyflow/react`) plus
  React Flow UI (shadcn-based node components), on the existing shadcn/Tailwind
  frontend.

Non-goals (v1)
- Partial re-execution with cached node outputs ("re-run from this node",
  ComfyUI-style caching). Stretch goal only; existing "regenerate scene" stays.
- User-authored code nodes or uploading custom node plugins from the UI. New node
  types are added by writing a Python class in the backend registry.
- Multi-user, sharing, permissions, workflow versioning beyond a snapshot per run.
- Parallel scene production inside the graph (today's default is sequential).
- Undo/redo history (nice-to-have; not required).

Anti-goals (a failure even if it technically works)
- The existing one-click flow (topic → storyboard → Produce → video) breaks or
  gets slower for the default workflow.
- A user-drawn graph can loop forever or burn the Groq daily quota unbounded.
- The live demo can hang with no visible reason (every failure must surface on a
  node).

## 3. Constraints

- Single user, **one production job at a time** (`app/services/job_manager.py`).
- Groq free tier: tight per-minute and daily token caps; backup key rotation
  already exists in `app/agents/llm.py`.
- Backend: FastAPI, SQLAlchemy + Alembic (migrations 0001–0003), LangGraph,
  Python 3.13, `uv`. 186 tests pass on `master` (2026-12-10).
- Frontend: Next.js 15, React 19, Tailwind 4, shadcn/ui (new-york, lucide),
  separate git repository at `frontend/`.
- Laptop: AMD Ryzen 5 5600H, 14 GB RAM, no NVIDIA GPU.
- Events: `app/pipeline/events.py` per-project pub/sub over SSE, with history.
  Workflow events today carry `agent`, `node`, `message`, `details`,
  `scene_id`, `scene_idx`.

## 4. Approaches considered

1. **Compile the saved graph to LangGraph at run time (chosen).** Each existing
   step becomes a registered node type; the saved graph JSON is validated and
   turned into a `StateGraph`; loops are edges leaving a router node's named
   branch. Reuses every agent, LangGraph's routing and streaming; the default
   workflow is a data file that mirrors today's graphs.
2. **Own graph interpreter.** Full control, but re-implements routing,
   streaming and state merging that LangGraph already provides. More work for
   the same result.
3. **Browser orchestrates per-node API calls.** Simplest backend, but a closed
   tab kills a multi-minute run and recovery is fragile; unsuitable for a live
   demo.

The user picked approach 1, editor first (before the SpecCoder quality fix).

## 5. Design

### 5.1 Concepts

- **Node type**: a backend-registered step (e.g. `render`). Declares: `type`,
  `label`, `category` (Studio / Scene / Output / Control), `scope`
  (`studio` | `scene` | `project`), `requires` (state keys it reads),
  `produces` (state keys it writes), `branches` (named outgoing branches; a
  plain node has one branch `next`), `params` (JSON-schema'd settings with
  defaults), and a Python callable.
- **Workflow**: a named graph = nodes (`id`, `type`, `params`, `position`,
  optional `parent` group id) + edges (`source`, `source_branch`, `target`).
- **Scene group**: a special container node `for_each_scene` holding the
  per-scene subgraph. It runs its inner graph once per storyboard scene
  (sequentially, with today's continuity context), then exits on branch
  `all_ready` or `some_failed`.
- **Edges are control flow.** Data travels in the shared LangGraph state, as
  today. Handles on nodes are labelled with the data a node produces (e.g.
  "storyboard", "spec", "video") so wiring is readable; validation checks data
  requirements (5.4).

### 5.2 Node library v1 (wrapping existing code)

| Type | Scope | Wraps | Branches | Key params (defaults = today) |
|---|---|---|---|---|
| `topic_input` | studio | entry | next | — |
| `researcher` | studio | `research_node` | next | enabled |
| `writer` | studio | `write_node` | next | model, system prompt |
| `director` | studio | `direct_node` | next | model, system prompt |
| `producer_review` | studio | `review_node` + `after_review` | approved, revise | max_revisions = 2 |
| `storyboard_gate` | project | persists scenes, then pauses until the user presses Produce (today's behaviour) | next | auto_continue = false |
| `for_each_scene` | project | `_produce_sequential` loop | all_ready, some_failed | max_scenes = 4 |
| `voiceover` | scene | `synth_tts` | next | enabled, voice |
| `spec_coder` | scene | `generate_spec` | next | model |
| `math_check` | scene | `mathcheck` | next | enabled |
| `raw_coder` | scene | `generate_code` | next | model |
| `render` | scene | `render_node` + `after_render` | ok, error, gave_up | max_attempts = 5 |
| `fixer` | scene | `fix_code` | next | model |
| `fallback_coder` | scene | `fallback_codegen` | next | — |
| `merge` | scene | `merge_node` + `after_merge` | ok, failed | — |
| `vision_qa` | scene | `critique_node` + `after_critique` | pass, reject, gave_up | enabled, model, max_attempts |
| `accept_scene` | scene | `accept_node` | (terminal) | — |
| `fail_scene` | scene | `fail_node` | (terminal) | — |
| `stitch` | project | `restitch` | (terminal) | — |

`render.error` reproduces today's routing: if the scene was compiled from a spec
and has not yet fallen back, the default workflow wires `error` to
`fallback_coder`, otherwise to `fixer`. To keep this expressible as plain edges,
`render` exposes four branches in practice: `ok`, `error_spec` (first failure of a
spec-compiled scene), `error`, `gave_up`. Same pattern for any router: every
decision today's code makes becomes a named branch.

Adding a node type later (e.g. `spec_coder_v2`, `layout_check`) = one Python
class registered in `app/workflow/registry.py`; it appears in the palette
automatically.

### 5.3 Params reach the existing code without rewriting it

Existing node functions read `get_settings()`. A per-node **settings overlay**
(a `contextvars.ContextVar` consulted by `get_settings()`, or a wrapper that
returns a patched `Settings` copy) applies a node's params for the duration of
its call. Router branch functions read their limit (e.g. `max_attempts`) from
node params instead of global settings. Prompt overrides are passed the same way
(the prompt modules read an override if present).

### 5.4 Validation (on save and before run)

A workflow is runnable only if:
1. Exactly one `topic_input`, one `storyboard_gate`, one `for_each_scene`, one
   `stitch`; the scene group contains at least one `accept_scene` and one
   `fail_scene`.
2. Every node is reachable from its scope's entry, and every non-terminal branch
   is connected to exactly one target.
3. Edges respect scope: scene-scope nodes only inside the group; no edges cross
   the group boundary except group-in / group-out.
4. **Bounded loops:** every cycle passes through a router node whose loop branch
   is bounded by a counter param (`max_attempts`, `max_revisions`). The validator
   rejects any other cycle. A global hard cap per scene (e.g. 12 node visits of
   any LLM node) backs this up at run time.
5. **Data requirements:** for every node, each key in `requires` is produced on
   every path from the entry to that node (simple forward data-flow analysis).
   Example: `render` requires `code`; a graph wiring `voiceover` straight to
   `render` is rejected with "Render needs code — connect SpecCoder or Raw Coder
   first".
6. Errors are returned as `{node_id | edge_id, message}` and shown on the canvas.

### 5.5 Compilation and execution

- `app/workflow/compiler.py` turns a validated workflow into two LangGraph
  graphs: the studio graph (from `topic_input` to `storyboard_gate`) and the
  scene graph (the group's inner graph). Project-scope nodes
  (`storyboard_gate`, `for_each_scene`, `stitch`) are orchestrated by the
  service layer, mirroring `generate_storyboard`, `produce_project` and
  `restitch` today.
- LangGraph node names are the workflow node ids, so streamed updates map 1:1 to
  canvas nodes.
- Every workflow event gains `graph_node_id` (canvas node id) and, for routers,
  `branch` (the branch taken) and `visit` (how many times this node has run in
  this scene). Existing fields stay so the current UI keeps working.
- **Parity:** the default workflow is stored as a JSON file in the repo
  (`app/workflow/default_workflow.json`) and loaded into the DB on startup if
  missing. A test asserts that compiling it yields the same nodes and edges as
  today's `build_studio_graph()` and `build_scene_graph()`. Once parity holds,
  the services run the compiled default instead of the hard-coded graphs.
- Each project stores a **snapshot** of the workflow JSON it ran with, so later
  edits to a workflow never change what an old run means.

### 5.6 Data model (Alembic migration 0004)

- `workflows`: `id`, `name`, `description`, `graph_json` (TEXT), `is_default`
  (bool, exactly one true), `created_at`, `updated_at`.
- `projects`: add `workflow_id` (nullable FK) and `workflow_snapshot`
  (TEXT, nullable; legacy rows stay null and run the default).

### 5.7 API

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/node-types` | Registry for the palette: type, label, category, scope, branches, params schema, requires/produces |
| GET | `/api/workflows` | List |
| POST | `/api/workflows` | Create (from scratch or `duplicate_of`) |
| GET / PUT / DELETE | `/api/workflows/{id}` | Read / save / delete (default cannot be deleted) |
| POST | `/api/workflows/validate` | Validate an unsaved graph; returns errors |
| POST | `/api/projects` | Existing; accepts optional `workflow_id` |
| GET | `/api/projects/{id}/workflow` | The snapshot plus per-node run state (for reopening a finished run) |

Per-node inputs/outputs for the inspector come from data already stored (scene
`spec_json`, `manim_code`, `treatment_md`, `error`, `qa_warning`, video and audio
paths, project `research_brief`, storyboard scenes) plus event `details`. No new
artifact store in v1.

### 5.8 Frontend

Libraries: `@xyflow/react` (React Flow 12) and React Flow UI components added via
the shadcn CLI from `ui.reactflow.dev` — at minimum Base Node, Node Header, Node
Status Indicator, Labeled Handle, Labeled Group Node, Button Edge, Zoom Slider.
Automatic layout of the default workflow with `@dagrejs/dagre` (or ELK) when a
workflow has no stored positions.

Screens:
1. **Workflows list** (`/workflows`): cards with name, description, node count,
   default badge; New, Duplicate, Delete.
2. **Editor** (`/workflows/[id]`):
   - Left: node palette from `/api/node-types`, grouped by category, searchable;
     drag onto the canvas.
   - Centre: React Flow canvas; Scene group drawn as a labelled group node;
     branch handles labelled (`ok`, `error`, `reject`, `revise`…); loop edges
     visibly curve back.
   - Right: inspector (shadcn Sheet/Card) with a form generated from the node's
     params schema; prompt params use a textarea.
   - Top bar: name, Validate, Save, Run (opens a topic dialog, creates a project
     with this workflow, navigates to the project).
   - Validation errors render as red rings on nodes/edges plus a list.
3. **Project page — Graph tab** (new tab beside the existing ones): the
   project's workflow snapshot, read-only, driven by SSE events: node status
   ring (idle grey, running animated, done green, failed red, skipped dim),
   active edge animated, badges for visits ("×3"), a scene selector (Scene 1–4)
   because the scene group runs once per scene. Clicking a node opens its
   inputs/outputs panel. The existing stepper/log tabs remain.

Home page: a workflow dropdown (default preselected) next to the topic input.

### 5.9 Calls made after the builder check (author's calls, open to change)

1. **Loop limits count the router's own visits.** Each router keeps a per-scene
   visit counter in state (`visits[<node_id>]`) and takes its `gave_up` branch
   when the counter reaches its `max_attempts` / `max_revisions` param. The
   validator's bounded-loop rule relies on this. Behaviour change from today,
   accepted: vision-QA rejections get their own budget (default 3, today's `vision_max_attempts`) instead of
   sharing the render budget. `fixer` has no limit param; the compiler test uses
   `render.max_attempts = 2` instead.
2. **Parity means "same behaviour under today's defaults"** (spec mode, TTS on).
   The default workflow is spec path → render; `raw_coder` exists in the palette
   and is reached only through `fallback_coder`. `ANIMIND_CODEGEN_MODE` no
   longer steers runs (raw mode = a workflow that wires `raw_coder`), nor do
   the loop/scene limits (`ANIMIND_MAX_SCENES`, `ANIMIND_MAX_SCENE_RETRIES`,
   `ANIMIND_VISION_MAX_ATTEMPTS` — now node params). Toggle and model params
   that map to a setting (`voiceover.enabled` ↔ `ANIMIND_TTS_ENABLED`,
   `vision_qa.enabled`, `researcher.enabled`, `math_check.enabled`, voice,
   models) default to "inherit the env value" and override it only when a
   workflow sets them explicitly (amended after the Phase 1 final review).
   `/api/config` reports the effective values and the default workflow. The parity test compares
   the default workflow's behaviour with stubbed node functions (visit order for
   ok / render-error / QA-reject scenarios) rather than graph identity.
3. **Run records are persisted.** New table `node_runs` (migration 0004):
   `id`, `project_id`, `scene_id` (nullable), `graph_node_id`, `visit`,
   `status`, `branch`, `started_at`, `finished_at`, `summary_json` (small
   outputs: error, QA issues, attempt numbers) and `artifacts_json` (paths to
   that visit's code, spec, video, frames). Node functions write per-visit
   artifacts into the scene directory instead of temp dirs (vision frames
   included; the writer outline is saved on the project). The inspector shows
   every visit (Fixer attempt 2 vs. 3). A finished run looks the same after a
   backend restart because the Graph tab is rebuilt from `node_runs`, not from
   the in-memory event history.
4. **Project failure is a node.** New terminal `fail_project`;
   `for_each_scene.some_failed` connects to it. `for_each_scene` has param
   `stop_on_failure` (default true = today's behaviour). No partial stitching.
5. **The built-in default is read-only.** It is synced from
   `default_workflow.json` on every startup (keyed by a `version` field in the
   file), so repo changes reach the DB. The editor shows it with a "Duplicate to
   edit" action. Users pick any workflow per project; a `PUT
   /api/workflows/{id}/default` endpoint lets one user workflow be the
   preselected choice. Legacy projects (no snapshot) are treated as having run
   the built-in default version 1.

## 6. Decided vs. left to the builder

Decided in this design: approach 1; editor first; React Flow + React Flow UI on
shadcn; control-flow edges with shared state; branch-per-decision routers;
bounded-loop validation; settings overlay for params; default workflow as a
repo JSON with a parity test; per-project snapshot; Graph tab on the project
page; non-goals listed in §2.

Left to the builder: file layout inside `app/workflow/` and the frontend;
colours and node styling (within the existing theme); dagre vs. ELK; exact
validator error wording; whether the settings overlay is a ContextVar or a
patched `Settings` copy; how many tests beyond the parity, validation and
compiler tests listed below.

## 7. Testing and acceptance

- Parity test: compiled default workflow ≡ today's studio and scene graphs
  (nodes, edges, branch targets).
- Validator tests: each rule in 5.4 has a passing and a failing case (including
  an unbounded cycle and a missing `code` producer).
- Compiler test: a modified workflow (vision QA removed; fixer limit 2) runs with
  stubbed node functions and visits nodes in the expected order.
- API tests for workflows CRUD and project-with-workflow creation.
- Frontend: existing `project-logic` tests keep passing; add tests for event →
  node-state reduction.
- Acceptance demo: run the default workflow on "Why does a boat float on water"
  and see every node light up; then run a variant with vision QA removed and
  confirm the canvas and the result reflect it.

## 8. Phases

### Phase 1 — Refactor (backend only; first deliverable)

Goal: the pipeline is built from node modules instead of hard-coded graphs,
with no visible change to the existing UI, and every run is recorded per node
so output changes can be measured.

1. `app/workflow/` package: node base class (requires, produces, branches,
   params schema, `run(state, params)`), registry, validator (§5.4), compiler
   (§5.5), settings overlay (§5.3), `default_workflow.json` (§5.9.5).
2. Move each step out of `scene_graph.py` and `studio_graph.py` into its own
   module, one file per node type (`app/workflow/nodes/<type>.py`), wrapping the
   existing logic without changing it. LLM nodes take `model` and prompt
   overrides as params; prompt texts stay in `app/prompts/`.
3. Services (`storyboard_service`, `production_service`) run the compiled
   default workflow; project-scope nodes (`storyboard_gate`, `for_each_scene`,
   `stitch`, `fail_project`) are orchestrated there. The hard-coded graph
   builders are deleted once the parity tests pass.
4. Migration 0004: `workflows`, `projects.workflow_id`,
   `projects.workflow_snapshot`, `node_runs` (§5.6, §5.9.3); per-visit
   artifacts saved in the scene directory.
5. Events gain `graph_node_id`, `branch`, `visit` (§5.5); old fields kept.
6. **Evaluation runner** (what makes later optimization easy): a CLI,
   `uv run python -m app.workflow.evaluate --workflow <file|id> --topics
   <file>`, that runs a workflow over a topic list one project at a time and
   writes a CSV per scene: status, render visits, fixer visits, QA verdict and
   issues, seconds per node, LLM tokens where available, final video path.
   Comparing two workflows = two runs of this command.

Acceptance: all existing backend tests pass; parity and validator tests pass;
the existing UI produces a video for "Why does a boat float on water" through
the compiled default workflow; the evaluation runner produces a CSV for a
2-topic list.

### Phase 2 — Editor UI

Workflows API (§5.7) and the frontend (§5.8): workflow list, editor, Graph tab
on the project page, workflow choice on the home page.

### Phase 3 — Output quality

New node types compared against the old ones with the evaluation runner:
`spec_coder_v2` with richer drawing primitives (filled rectangles, lines,
labels, explicit width/height), a beat-coverage check (every storyboard beat
appears in the spec), and `layout_check` (geometry check after compile, per
EcoVid). Designed separately when Phase 1 is done.

## 9. Risks

| Risk | Mitigation |
|---|---|
| Refactor breaks today's pipeline | Parity test first; services switch to the compiled graph only when it passes; keep old builders until then |
| User graph burns quota | Bounded-loop validation + per-scene node-visit hard cap + single job at a time |
| React Flow UI components lag React 19 / Tailwind 4 | Pin versions; components are copied into the repo (shadcn model) and can be patched |
| Scope creep toward full ComfyUI | Non-goals in §2; caching/partial re-run only after v1 ships |
