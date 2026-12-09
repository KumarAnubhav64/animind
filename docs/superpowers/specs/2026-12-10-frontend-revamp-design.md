# AniMind Frontend Revamp (Phase 2) — Design

Date: 2026-12-10 · Status: draft for approval · Owner: Kumar Anubhav
Extends: `2026-12-10-workflow-editor-design.md` §5.7–5.8 (workflow API, editor, Graph tab).

## 1. Brief

**Subject.** AniMind is a small animation studio staffed by AI agents: a Writer,
a Director, a Producer, a SpecCoder, a Renderer, a Fixer, a Vision Checker.
Given one question, they storyboard, draw, check and re-take scenes until a
narrated explainer video comes out.

**Audience.** The minor-project jury and fellow students first; teachers who
would use it second. They watch a live run for a few minutes.

**Primary job.** Make the studio's work *visible*: what each agent is doing
right now, where a scene loops back for another take and why, and what came
out. Then let the user rearrange the studio (the workflow editor) and compare
studios (results).

**What the current UI lacks.** Stock shadcn neutral theme, Geist, a stepper and
accordion; the pipeline, its loops and the per-node records added in Phase 1
are invisible; nothing distinguishes it from any template.

## 2. Visual identity: "the edit suite"

The vocabulary of a film studio fits the product literally (the agents are
already called Writer/Director/Producer; retries are *takes*; scenes come from a
*storyboard*). The interface is a drafting table for the pipeline and a dark
monitor for the picture.

**Colour** (light drafting surface; the monitor stays Manim-dark so videos sit
naturally):

| Token | Hex | Use |
|---|---|---|
| `paper` | `#EDF0F2` | app background, graph canvas (with a faint 24 px grid in `rule`) |
| `ink` | `#1E2A33` | text, node outlines |
| `rule` | `#C9D1D7` | grid, dividers, idle edges |
| `monitor` | `#1C1C1C` | video monitor and frame thumbnails (Manim's own background) |
| `signal` | `#2F86B8` | the one accent: active node, running edge, primary actions |
| `take` | `#D9922E` | loops and retries ("take 3"), warnings |
| `pass` / `fail` | `#3E8E63` / `#C4473F` | node outcome rings, check results (always with text) |

Dark theme: `paper` → `#20262B`, `ink` → `#E3E8EC`, `rule` → `#36414A`; the
monitor and status colours stay.

**Type.** One family with real width axes, so hierarchy comes from width and
weight, not from a second face: **Archivo** (Google Fonts, variable `wdth` 62–125).
Node titles and the slate use Archivo Condensed at 600; body Archivo 400 at
16/24; numbers tabular. Code panels (spec JSON, Manim) use **JetBrains Mono**,
and only there. Scale (px): 13 / 15 / 16 / 20 / 28 / 44. Sentence case
everywhere; no uppercase eyebrows.

**Principles**
1. The pipeline is the hero. Every screen with a run puts the live graph where
   the eye lands; everything else is quiet.
2. Loops read as takes. A node that runs again shows "take 2", "take 3" in
   `take` amber, and its loop-back edge animates once per take. This is the one
   orchestrated motion; nothing else moves on its own.
3. The monitor is sacred. Video and frames always sit on `monitor` black at
   16:9, never cropped, never tinted.
4. Structure is information. Borders mark containers that exist in the data
   (the scene group in the graph, a scene panel); numbering appears only where
   order is real (scenes, takes).
5. Plain words from the user's side: "Make the video", "Rearrange the studio",
   "Compare studios"; errors say what failed and what to do.

## 3. Screens

### 3.1 App shell

Left rail (collapsible): **New explainer**, **Projects** (recent, with 16:9
first-frame thumbnails), **Studios** (workflows), **Results**. Theme toggle at
the bottom. No top bar; each page has its own title line.

### 3.2 Home — the slate

```
┌──────────────────────────────────────────────────────────────┐
│  What should the studio explain?                              │
│  ┌──────────────────────────────────────────────┐ [Make it]  │
│  │ Why does a boat float on water?               │            │
│  └──────────────────────────────────────────────┘            │
│  Audience  [Beginner ▾]   Studio  [Quality v2 ▾]              │
│                                                               │
│  Recent takes                                                 │
│  ▢▢▢▢  ▢▢▢▢  ▢▢▢▢   (16:9 monitor thumbnails + topic + state) │
└──────────────────────────────────────────────────────────────┘
```
The headline is the question itself in large condensed type; the input is the
hero. Studio picker defaults to the default workflow.

### 3.3 Project — the edit suite (main revamp)

```
┌─────────────────────────────── title: topic ─── state ─────────┐
│ ┌──────── monitor 16:9 ────────┐ ┌──── storyboard ───────────┐ │
│ │   final video / live scene   │ │ 1 ▢ Pressure…   ready      │ │
│ │                              │ │ 2 ▢ Archimedes  take 2     │ │
│ └──────────────────────────────┘ │ 3 ▢ Average…    waiting    │ │
│                                  └────────────────────────────┘ │
│ ┌──────────────────── pipeline (live graph) ─────────────────┐ │
│ │ Studio: Writer → Director ⇄ Producer                        │ │
│ │ Scene 2 ▾: Voice → SpecCoder → Layout ⇄ Repair → Render …   │ │
│ │                        (take 2) ↺                           │ │
│ └─────────────────────────────────────────────────────────────┘ │
│                            inspector drawer → (node selected)   │
└─────────────────────────────────────────────────────────────────┘
```
- Graph: the project's workflow snapshot, laid out (stored positions or dagre),
  read-only. Node state from events + node runs: idle (rule outline), running
  (`signal` ring, pulsing once per second at most), done (`pass` tick),
  failed (`fail`), skipped (dimmed). Scene selector switches the scene group's
  state between scenes.
- Inspector drawer: per node, every take as a row (take n, branch taken,
  seconds); expanding a take shows its artifacts: spec JSON, code, layout
  defects (list with object ids), vision check items (pass/fail/uncertain with
  evidence), frames (contact sheet), render video.
- Storyboard: scene panels with narration excerpt, state, take count; editing
  narration and regenerating a scene keep today's behaviour.
- Existing activity log moves to a "Log" tab under the graph.

### 3.4 Studios (workflows) list and editor

List: rows with name, description, node count, built-in badge, default marker;
actions Duplicate, Edit (non-built-in), Set as default, Delete.

Editor:
```
┌ palette ┐ ┌──────────── canvas (paper grid) ───────────┐ ┌ inspector ┐
│ Studio  │ │  [Writer]→[Director]⇄[Producer]→[Gate]      │ │ Render    │
│ Scene   │ │        ┌── for each scene ───────────────┐  │ │ max takes │
│ Control │ │        │ [Voice]→[SpecCoder v2]→[Layout]│  │ │ [5]       │
│ Output  │ │        │        ⇅            [Repair]   │  │ │           │
│ search  │ │        └────────────────────────────────┘  │ │           │
└─────────┘ └─────────────────────────────────────────────┘ └───────────┘
 top line: name · Check · Save · Make a video with this studio
```
- Drag node types from the palette; connect branch handles (labelled `ok`,
  `error`, `defects`, `fail`…); delete with the key or the node toolbar.
- Inspector form generated from the param schema (`bool` switch, `int` stepper
  with min/max, `select`, `text` area for prompts, `str` for model).
- **Check** runs server validation; issues appear as red rings on the node/edge
  and a list that focuses the node when clicked. Save is blocked while issues
  exist. Built-in studios open read-only with "Duplicate to edit".

### 3.5 Results — compare studios

Per workflow (rows) × metric (columns): videos made, scene pass rate, mean
takes per scene, layout defects per scene, vision-check failures per scene,
minutes per scene — computed by the backend from stored projects and node runs
(same definitions as the evaluation runner). One horizontal bar chart per
metric, workflows side by side, values printed on the bars.

## 4. Backend additions needed

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/node-types` | registry `describe()` for the palette |
| GET / POST | `/api/workflows` | list / create (blank or `duplicate_of`) |
| GET / PUT / DELETE | `/api/workflows/{id}` | read / save (non-built-in only; 409 if built-in) / delete (not default, not built-in) |
| PUT | `/api/workflows/{id}/default` | make default (enforces exactly one) |
| POST | `/api/workflows/validate` | validator issues for an unsaved graph (incl. param validation) |
| GET | `/api/projects/{id}/workflow` | snapshot + node runs (per node, per scene, per take, with summary and artifact URLs) |
| GET | `/api/artifacts/{path}` | serve a stored artifact under the media root (path-traversal safe) |
| GET | `/api/results` | per-workflow aggregate metrics (definitions in §3.5) |

Also closes Phase 1 parked items: param validation in the validator (types,
min/max, select options, bool), `is_default` uniqueness, and run ids so a
regenerated scene's takes don't mix with older ones (`node_runs.run_id`).

## 5. Libraries and constraints

- Next.js 15, React 19, Tailwind 4, shadcn (existing). Add `@xyflow/react` 12,
  React Flow UI components via the shadcn CLI (Base Node, Node Header, Node
  Status Indicator, Labeled Handle, Labeled Group Node, Button Edge, Zoom
  Slider), `@dagrejs/dagre`, `next/font` for Archivo and JetBrains Mono. No
  chart library: bars are plain SVG/CSS.
- Frontend repo: `/home/kumar-anubhav/Documents/Projects/animind/frontend`
  (separate git repo, no remote). Work on a branch there.
- Quality floor: keyboard-operable editor (tab through nodes, Delete removes),
  visible focus, `prefers-reduced-motion` disables the take animation and
  pulsing, status never colour-only, responsive down to 1024 px for the editor
  and 375 px for home/project (graph scrolls).

## 6. Out of scope

Multi-user, sharing, undo history beyond React Flow defaults, partial re-run
from a node, mobile editing.
