# AniMind Phase 3 — Output Quality — Design

Date: 2026-12-10 · Status: draft for approval · Owner: Kumar Anubhav
Builds on: `2026-12-10-workflow-editor-design.md` (Phase 1 shipped in PR #1).
Evidence: `reports/Code rendered explainer design evidence.md` (28 papers, full text).

## 1. Intent and why

Phase 1 made every pipeline step a swappable, measured node. Live runs on the
new code show the pipeline **cannot produce a passing scene**: the (now
working) vision QA correctly rejects scenes for unfilled wireframe shapes,
missing elements, detached arrows and overlapping labels; the Fixer then
rewrites raw Manim code with gpt-oss-20b and breaks its syntax; the scene fails
after 5 renders. Two runs of "Why does a boat float on water" failed identically
(render 5, fixer 4, QA 2 rejects).

The literature review concluded the architecture is right (planner → declarative
spec → deterministic compiler is the best-supported design; ALGOGEN 99.8% vs
82.5% direct; GeoSVG-RL anchor accuracy 78.6 vs 31.7 without a layout plan) but
three things are wrong:

1. **Wrong repair surface** — repairing compiled code with a small model; repair,
   not perception, causes most degradations (13 of 17, StructCritic).
2. **Wrong gate** — a VLM on 3 screenshots catches 34.2% of layout defects; a
   deterministic geometry check before render catches 94.1% (EcoVid).
3. **Thin vocabulary** — outline-only shapes, one `scale`, connectors fixed once,
   estimated text sizes.

Phase 3 fixes those, then **measures** the improvement with the Phase 1
evaluation runner. The before/after comparison (and a three-way ablation the
literature lacks: direct code vs. spec→compiler vs. spec→compiler + geometry
gate + spec repair) is the minor project's research result.

Success: the boat topic and most of a 10-topic set produce videos that pass the
geometry gate and the vision checks, with a reported, repeatable before/after
table.

## 2. Goals, non-goals, anti-goals

Goals (Phase 3a — this design)
- G0. Renders can never hang (fix the lost-child-exit hang found in evaluation).
- G1. Richer spec vocabulary: filled, sized shapes; lines/polylines/polygons;
  groups/containers that move as a unit; connectors bound to object ids and
  anchor sides that follow their objects; labels placed by relation.
- G2. Deterministic geometry gate on **measured** Manim bounds, before render,
  with defects keyed by spec object id; plus a deterministic beat-coverage check.
- G3. Repairs edit the **spec**, never compiled code: a spec-repair node on the
  strongest available model, schema-validated, best-candidate kept, no
  regressions accepted.
- G4. Vision QA becomes binary, spec-grounded checks (pass/fail/uncertain per
  check, citing object ids) and routes failures to spec repair.
- G5. All of the above ship as **new node types and a new built-in workflow**;
  the Phase 1 default stays as the baseline workflow so the comparison is fair.
- G6. Evaluation: a 10-topic set, three workflows (direct code, baseline v1,
  quality v2), layout-defect counts in the CSV, a short results table.

Non-goals (Phase 3b or later)
- Replacing named regions with a relation/constraint layout solver (report rank 4).
- Failure memory and auto-promoted compiler rules (rank 6).
- Sentence-anchored timing (rank 7), icon/SVG asset expansion (rank 8).
- Human-labelled defect study with two annotators (planned for the write-up
  phase; this design only produces the data it needs).
- Fine-tuning any model (no GPU).

Anti-goals
- The baseline workflow's behaviour changes (it must remain the "before").
- Old specs (v1 vocabulary) stop compiling.
- The repair loop can make a scene worse than its best earlier candidate.
- The geometry gate rejects intended contact (label inside its box, arrow touching
  its target) — SGA shows unexempted critics halve readability scores.

## 3. Constraints

- Groq free tier: gpt-oss-120b (planning, spec, spec repair), gpt-oss-20b,
  qwen3.8-27b (vision; the router's `claude-opus-4-8` is unavailable). Daily
  token caps; backup key rotation exists.
- Manim CE 0.21, Python 3.13, `uv`; laptop without GPU; renders are 5–60 s.
- Phase 1 contracts: node types in `app/workflow/nodes/`, workflow JSON,
  validator rules (bounded loops, data requirements), compiler, `node_runs`,
  evaluation runner, event contract for the existing UI.

## 4. Approaches considered

- **A (chosen).** Extend the declarative spec; repair the spec; deterministic
  geometry gate; VLM demoted to binary checks. Matches the evidence ranking 1–3, 5.
- B. Drop the spec; stronger LLM writes raw Manim; rely on the vision loop.
  Rejected: loses exact geometry (no gate possible), evidence favours structure.
- C. A plus a raw-Manim "escape hatch" op. Deferred: reintroduces code-breaking
  risk; revisit only if a topic needs a primitive the spec lacks.

## 5. Design

### 5.1 Render-hang fix (G0)

`app/pipeline/renderer.py:render_manim`: after `asyncio.wait_for(...)` times out,
`proc.kill()` is followed by an **unbounded** `await proc.wait()`; when the
child's exit notification is lost (observed: manim exited, left a zombie, the
loop never reaped it) the scene hangs forever. Fix: every wait on the child is
bounded (`wait_for(proc.wait(), 10)`), with a fallback non-blocking
`os.waitpid(pid, WNOHANG)` reap and a clear error ("render process did not
report exit"). Also bound `communicate()` by the existing 300 s. A regression
test simulates a child whose exit is never delivered.

### 5.2 Spec vocabulary v2 (G1)

Additive and backward compatible: every v1 spec still validates and compiles to
the same code. New fields on `SpecAction` and new op values:

| Capability | Spec form | Compiles to |
|---|---|---|
| Sized shapes | `add_shape` with `shape: "rect"`, `width`, `height` (frame units) | `Rectangle(width, height)` |
| Fill | `fill` (palette color), `fill_opacity` (0–1; default 0.85 when `fill` set) | `.set_fill(color, opacity)` |
| Lines / polylines / polygons | `shape: "line"`, `"polyline"`, `"polygon"` with `points: [[x,y],...]` (relative to the shape's anchor) | `Line`, `VMobject().set_points_as_corners`, `Polygon` |
| Groups / containers | `add_group` with `id`, `children: [ids]`, optional `container: true` (draws a rounded box around children) | `VGroup`; `SurroundingRectangle` for containers; moves/animations target the group |
| Bound connectors | `connect` with `from`, `to`, `from_anchor`, `to_anchor` (`top|bottom|left|right|center`), `style: arrow|line|double` | `always_redraw(lambda: Arrow(a.get_<anchor>(), b.get_<anchor>(), buff=…))` so it follows moves |
| Relational labels | `label` with `target`, `relation: inside|above|below|left|right` | `next_to` / `move_to` + measured `Text` bounds |

`validate_ids` extends to the new ops (group children exist, connector
endpoints exist, `points` well-formed, `fill_opacity` in range). Each spec
object's compiled mobject is tagged with its spec id (an attribute set in the
generated code) so the geometry probe can map bounds back to ids. The SpecCoder
prompt gains the new vocabulary with two good/bad examples (filled water tank;
arrow bound to a hull).

Ships as new node type `spec_coder_v2` (same node contract as `spec_coder`, new
prompt key `spec_coder_v2`); the compiler change itself is shared (v1 specs
unaffected).

### 5.3 Geometry probe and gate (G2)

**Probe.** Run the compiled scene through Manim with a probe header and no frame
output (Manim's dry-run mode) — seconds, not a render. The probe wraps
`Scene.play`/`Scene.wait` to snapshot, at every rest state (end of each `play`,
each `wait`, and end of `construct`), the bounding box, fill/stroke colour and
opacity, font size (for text), z-index and parent group of every mobject that
carries a spec id, plus the beat index. Output: JSON written next to the scene.
Bounds are measured from real mobjects (text included), not estimated.

**Checks** (thresholds from EcoVid's Manim settings; frame 14.2 × 8):

| Check | Rule | Exempt |
|---|---|---|
| Overlap | ρ = area(A∩B)/min(area A, area B) > 0.15 for co-visible objects not in a parent/child or label-target relation | label `inside`/on its target; connector endpoints touching their from/to; group members vs their container |
| Out of frame | any part outside the safe area (0.7-unit margin) | — |
| Clearance | text boxes closer than 0.2 units to an unrelated object | same exemptions |
| Text size | rendered font size < 20 | — |
| Contrast | text colour vs. the fill behind it < 2.5:1 | — |
| Empty frame | content bounding box covers < 25% of the safe area at the last rest state of a beat that adds ≥ 2 objects | title-only beats |
| Beat coverage | an object a beat adds is absent or invisible (opacity 0, zero size, fully off-frame) at that beat's end | objects removed in the same beat |

Severity: overlap ρ ≥ 0.5, out-of-frame, coverage → **blocking**; others →
warning (reported, repaired once, never block on their own).

**Node** `layout_check` (scene scope, between `math_check` and `render` in the
v2 workflow): runs probe + checks; branches `ok` (no blocking defects),
`defects` (→ `spec_repair`), `gave_up` (visit ≥ `max_attempts`, default 3 →
`render` anyway with the best candidate, warnings recorded). Produces
`layout_defects` (list of `{check, severity, object_ids, beat, detail, suggestion}`;
`suggestion` is a concrete move, e.g. "move `label_force` below `hull`: shift
y by −0.6"). Node-run summary records the counts per check for the evaluation CSV.

### 5.4 Spec repair (G3)

**Node** `spec_repair` (scene scope; model param default `planner_model`, i.e.
gpt-oss-120b): input = current spec JSON, the narration/visual intent, and a
structured defect list from `layout_check` (`layout_defects`) or `vision_checks`
(`qa_failures`), each keyed by object id. Prompt: describe-then-instruct —
restate each defect, then return the **full revised spec** plus a `changes`
list and a `preserve` list (objects that must not change). Output is parsed as
`SceneSpec`, validated (`validate_ids`, schema); invalid output is retried once
with the errors, then discarded. Recompiles to code; never touches code text.

**Best-candidate rule.** The scene state keeps `best_spec`/`best_score`
(score = blocking defects × 10 + warnings + failed vision checks × 5). A repaired
spec replaces the current one only if its score after the next check is not
worse; otherwise the node reverts to `best_spec` and marks the defect as
"unrepairable" for that visit. Loop bound: `spec_repair` is reached only from
routers with visit limits (`layout_check.max_attempts`,
`vision_checks.max_attempts`).

The raw-code `fixer` remains for the `raw_coder`/`fallback_coder` path and the
direct-code workflow only; in the v2 workflow a render error on a spec-compiled
scene goes to `spec_repair` with the error text, and to `fallback_coder` only
after `spec_repair` has been tried.

### 5.5 Vision checks (G4)

**Node** `vision_checks` (replaces `vision_qa` in v2): builds a checklist from
the spec, one binary item per requirement that geometry cannot verify — e.g.
"object `water` is a light-blue filled rectangle", "arrow `buoyancy` points up
from `hull`", "equation `rho_avg` is legible" — max 12 items; samples 8 frames
(beat ends) instead of 3; asks the VLM for `{item_id, verdict: pass|fail|uncertain,
evidence}` per item (describe-then-judge). Branches: `pass` (no `fail`),
`fail` (→ `spec_repair` with `qa_failures`), `gave_up` (visit ≥ `max_attempts`,
default 2 → accept with warning, keeping the best candidate). `uncertain` never
fails a scene. Fail-open on VLM outage remains (recorded as `qa_warning`).

### 5.6 Workflows (G5)

Built-in workflows (all in `app/workflow/`, synced at startup like the default):

| Name | Purpose | Scene path |
|---|---|---|
| `Default` (v1, unchanged) | baseline | voiceover → spec_coder → math_check → render ⇄ fallback/fixer → merge → vision_qa |
| `Quality v2` | Phase 3 | voiceover → spec_coder_v2 → math_check → layout_check ⇄ spec_repair → render (error → spec_repair, then fallback_coder) → merge → vision_checks ⇄ spec_repair → accept |
| `Direct code` | ablation | voiceover → raw_coder → render ⇄ fixer → merge → vision_qa |

The default for new projects switches to `Quality v2` only when the user
chooses (after seeing the evaluation); until then `Default` stays default.

### 5.7 Evaluation (G6)

- Topic set `scripts/topics_eval10.txt`: 10 topics across maths, physics,
  chemistry, CS (includes the boat and derivative topics).
- Runner additions: CSV columns `layout_checks`, `layout_blocking_defects`
  (from `layout_check` summaries), `spec_repairs`, `vision_check_fails`;
  per-run timeout per scene (so a stuck run cannot block the batch).
- `scripts/eval_summary.py`: aggregates CSVs into a markdown table per
  workflow: scene pass rate, mean renders/scene, layout defects/scene, VLM
  check pass rate, seconds/scene.
- Runs: Direct code, Default v1, Quality v2 on the same 10 topics (rate-limit
  permitting; runs can be resumed per topic).

### 5.8 Calls made after the builder check (author's calls)

1. **Separate v2 schema and compile mode.** `SceneSpecV2` (subclass of
   `SceneSpec` with the new fields/ops) is what `spec_coder_v2` and
   `spec_repair` request and parse. `compile_spec(spec, mode="v1"|"v2")`: v1 is
   the current path, byte-identical (golden test); v2 enables the new ops,
   spec-id tagging and exact placement. The baseline `spec_coder` keeps the v1
   schema, so the model never sees v2 fields there.
2. **Fair metrics for baselines.** The evaluation runner probes every workflow's
   **final scene code** offline after the run: v1 scenes are recompiled from
   their stored spec in a `v1+tags` mode (adds id tags only; positions
   unchanged, verified by test); raw-code scenes are probed untagged, keyed by
   mobject index, with containment-only exemptions. **Scene pass** = accepted
   via `accept_scene` with no `gave_up` branch taken anywhere in that scene;
   "produced a video" is reported separately.
3. **In v2 the spec is authoritative for position and size.** `at` + `width`/
   `height` are honoured exactly; region placement remains a convenience that
   resolves once to a fixed position; no grow-to-fill for sized shapes, no
   free-space nudging, no silent clamping (the gate reports out-of-frame
   instead). Layout-check suggestions are absolute targets (`at: [x, y]`,
   `width`, `height`) that spec repair can copy into the spec.
4. **Safe area = AniMind's own content band**, not EcoVid's margin: x ∈
   [−6.75, 6.75], y ∈ [−2.5, 2.2] (title band above, subtitle band below),
   with a 0.2-unit clearance rule; the title is included in overlap checks as a
   pseudo-object `title`.
5. **8 frames as one contact sheet** (2×4 tiled image, ~1280 px wide) in a
   single VLM call, fitting the Groq request cap (EcoVid uses a 9-frame sheet).
6. **Best candidate compares like with like.** Layout-stage score (blocking ×
   10 + warnings) only against other layout-stage candidates; vision-stage
   score (fraction of failed items) only against other rendered candidates.
   Each render's video is already kept per visit in `runs/`; state tracks
   `best_video_path`. Spec repair may not delete or rename an object unless a
   defect names it (enforced: such candidates are rejected). Every spec repair
   routes back through `layout_check` (its `max_attempts` default raised to 4).
7. **Vision checks include up to 2 narration-relevance items** ("the frames show
   that average density is lower than water's"); a relevance failure goes to
   `spec_repair` with the narration and intent, which may add or change
   objects (preserve-list rule still applies to untouched ones).

## 6. Decided vs. left to the builder

Decided: approach A; additive spec v2 with the table in 5.2; tagging compiled
mobjects with spec ids; dry-run probe with rest-state snapshots; the thresholds,
exemptions and severities in 5.3; spec repair on the planner model with the
best-candidate rule; binary vision checks on 8 frames; three built-in
workflows with `Default` unchanged as baseline; 10-topic evaluation.

Left to the builder: probe implementation details (how play/wait are wrapped,
JSON format), exact prompt wording, the checklist generator's phrasing, contrast
calculation for gradients/strokes (use fill colour), how `points` are scaled,
summary-table formatting.

## 7. Testing and acceptance

- Unit: each new op compiles and renders (one smoke render per primitive);
  v1 specs compile byte-identical to before (golden test over the repo's
  example specs); each geometry check has a must-flag and a must-pass fixture,
  including every exemption; best-candidate rule never accepts a worse score;
  vision checklist generation from a spec; render-hang regression.
- Workflow: `Quality v2` validates; stubbed parity-style tests for the new
  routes (layout defects → spec_repair → layout ok → render; vision fail →
  spec_repair → re-render).
- Acceptance: live run of the boat topic with `Quality v2` produces a final
  video whose last layout check has 0 blocking defects; the 10-topic
  evaluation completes for all three workflows (or documents rate-limit gaps)
  and the summary table is committed to `docs/results/`.

## 8. Risks

| Risk | Mitigation |
|---|---|
| Dry-run probe diverges from real render | Probe runs the same compiled code and Manim version; a test compares probe bounds with bounds read from a real render for one scene |
| Spec repair loops without progress | Visit limits + best-candidate rule + "unrepairable" marking |
| VLM still unreliable | Binary items, `uncertain` never fails, geometry is the gate |
| Free-tier token caps stall the evaluation | Resumable per topic, backup key, run over two days if needed |
| Prompt grows past token budget with new vocabulary | Existing token-budget fitting; vocabulary kept to the table in 5.2 |

## 9. Phases

- **3a (this design):** G0–G6.
- **3b:** relation/constraint layout replacing regions, failure memory and
  compiled rules, sentence-anchored timing, asset expansion, human-labelled study.
- Phase 2 (editor UI) follows 3a, showing `Default` vs `Quality v2` side by side.
