# Phase 3b design: diagram kits and an icon library

Date: 2026-12-10. Status: draft for approval.
Evidence base: `reports/Code rendered explainer design evidence.md` and the four notes in `research_notes/Code rendered explainer design evidence/` (28 papers, full text). Paper names below refer to those notes. Each decision records its evidence and whether that evidence is direct, analogous (another domain) or an inference.

## 1. Why we are doing this

The videos still look poor. In the two diagnosed projects (757e1e203130 boat, f0cd5e511877 mail):

- The Quality v2 studio produced filled shapes without gross overlaps, but they were unlabelled abstract rectangles. Every scene hit `layout_check` → `gave_up` after 4 checks and 3 repairs, and the vision checks passed anyway.
- In the mail video, the spec failed on every scene. The pipeline fell back to raw LLM Manim code, which produced outlines, overlaps and empty frames.

Root causes: (a) the LLM has to invent every coordinate and shape at too low a level; (b) spec generation often fails on the free-tier model; (c) the vision judge is lenient; (d) there are no concept-level visuals (icons, diagram patterns).

The research supports this reading. LLMs choose sensible relations but are poor at turning them into non-overlapping coordinates: Co-DSL measured 15–35% layout validity with raw LLM coordinates against 95–100% with a solver. Systems draw well when a deterministic component owns coordinates, measurement and attachment, and the LLM owns intent.

**Goal:** raise the level the LLM works at. The LLM picks a diagram kit and fills named slots (labels, values, steps, icons). The kit decides layout, labels and animation. The existing spec → compiler → geometry gate → spec repair loop stays.

**Success means:** on the 10 eval topics, the Kits studio has a clearly lower geometric defect rate, a lower raw-code fallback rate and no unlabelled shapes compared with Quality v2. Its frames look like real explainer diagrams (labelled boxes, arrows, icons), not abstract rectangles.

### Goals
- Six diagram kits that cover most explainer scenes.
- A vendored icon library of about 40 real-world objects.
- Every shape a kit draws has a label.
- Stricter checks that catch unlabelled shapes and off-topic frames.
- A fourth studio, "Kits", and a four-way evaluation.

### Non-goals (this phase)
- Sentence-anchored timing (report rank 7). It is valuable, but not the current failure.
- Failure memory and compiled rules (rank 6). One small rule (mandatory labels) is included.
- Model changes, fine-tuning or a paid router.
- Replacing the 3×3 region grid for free-form objects (rank 4). Kits sidestep it.
- Frontend changes beyond what the studio list needs automatically.

### Anti-goals (failure even if it "works")
- **Homogenised videos**, with every scene the same card stack. EcoVid's fixed template pushed layout similarity from 0.466 to 0.963 and lowered aesthetics 98.6 → 93.8.
- **Kits that hide the content.** A kit is wrong if it fills slots with generic words instead of the narration's claim.
- **Breaking the existing studios.** Direct code, Default and Quality v2 must behave exactly as today.

## 2. Constraints

- **Groq free tier.** gpt-oss-120b writes specs and repairs, gpt-oss-20b fixes raw code, and qwen3.8-27b is the text and vision fallback. Rate limits and daily caps apply.
- **No GPU, no training.**
- The backend `--reload` restarts on any `app/` edit and kills running productions. Live runs must not overlap with edits.
- 467 backend tests must keep passing.

### Groq constraints and the decisions they drive
- **G1. Groq stays.** gpt-oss-120b is mid-pack, about level with Qwen3-235B and DeepSeek-V3.1 (SimuScene, Avg@8 14.0 vs 15.1 and 14.5). With a declarative format and a deterministic renderer, open models of this class reach 99–100% success (ALGOGEN). EcoVid's harness cut defects to 0.2–6.3% on every backbone. *Direct evidence on the model class; analogous on the task.*
- **G2. 120b writes specs and repairs. 20b never edits code in the Kits studio.** gpt-oss-20b scored 10.5 against 14.0 for 120b (SimuScene). A general model not trained for revision degrades under feedback (VCD's ChartMaster: execution 93.7 → 71.9, even with gold diagnostics). *Direct on model size, analogous on task.*
- **G3. Keep the token count per scene small.** Kit specs are much shorter than coordinate specs. Kit choice happens in the same SpecCoder call, with no separate router call. LASEV reports a 5× cost reduction from template-based generation.
- **G4. One VLM call per check round, on the existing 8-frame contact sheet.** This is already implemented, and it fits the 8K TPM vision limit.

## 3. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | **Kits as a `use_kit` op inside SceneSpecV2.** The compiler expands each kit into ordinary v2 objects (rect, label, connect, group, asset). | Smallest change. The geometry gate, checklist, spec repair and best-candidate logic all keep working because they see normal v2 object IDs. Free objects can sit next to a kit. | **Chosen** |
| B | A separate KitSpec format with its own compiler and studio | Cleaner prompt, but gate, repair, scoring and checklist must be rewired for a second format | Rejected: same result, more work |
| C | Only add few-shot examples per scene type to the SpecCoder prompt | Cheapest, but the LLM still writes every coordinate, which is root cause (a) | Rejected |

The user handed me the choice of approach ("write every decision that you take"), so A is my call.

## 4. Decisions

### D1. Keep spec → compiler → geometry gate → spec repair
Every strong system puts an object-keyed geometric layer between plan and code: OmniManim overlap 0.763 vs 0.628 for direct LLM code, GeoSVG-RL anchor accuracy 78.6 vs 31.7, ALGOGEN 99.8% vs 82.5%. Geometry gates catch 94.1% of defects, against 34.2% for VLM stills (EcoVid). *Direct.*

### D2. Kits are a macro op that expands into v2 primitives at compile time
New op: `{"op": "use_kit", "id": "k1", "kit": "<name>", "slots": {...}, "region": "full|left|right"}`.
- The compiler expands it into v2 actions with deterministic child IDs (`k1.step1`, `k1.step1.label`, `k1.e1`…). The geometry probe, layout checks, checklist and spec repair then address kit parts by ID, which gives exact localisation for free (VCD: code localisation beat category-only signals, L 72.2 vs 70.7).
- Evidence for high-level skills: removing LiveFigure's skill library (add_container, add_block, add_connector) dropped its VLM score 7.28 → 5.47, its largest ablation. Co-DSL Group concepts treated as one unit: solved rate 81% vs 73% without hierarchy. LASEV's templates "expose controllable slots". *Analogous (slides and 3D rooms), consistent.*

### D3. Kits lay out with Manim's own measured bounds, not estimated sizes
Kit code uses `VGroup.arrange(...)`, `next_to(...)`, `scale_to_fit_width(...)` and `Text` measured at runtime. It does not use precomputed coordinates from estimated text widths. GeoSVG-RL: a verifier that measured rendered text scored text-in-box 83.0, against 65.4 for one that parsed without measuring. The geometry probe still verifies the result. *Direct on mechanism.*

### D4. Six kits, built in two waves
These are the kits the handoff names. Each has a one-line "use when" that goes into the prompt.

| Wave | Kit | Use when | Slots (min–max) |
|---|---|---|---|
| 1 | `pipeline` | a process or flow with ordered steps (mail delivery, binary search steps, photosynthesis inputs → outputs) | `steps`: 2–5 × {label, icon?, note?}; `direction`: right\|down |
| 1 | `labelled_diagram` | one main object with named parts (cell, boat hull, transformer) | `center`: {label, icon? or shape}; `parts`: 2–6 × {label, side?} as callouts |
| 1 | `comparison` | two things side by side (before/after, AC vs DC) | `left`, `right`: {title, icon?, points: 1–3}; `verdict?` |
| 2 | `force_diagram` | forces on a body (lever, floating boat) | `body`: {label, icon? or shape}; `forces`: 1–4 × {label, direction, magnitude: 1–3}; `ground?`, `fluid?` |
| 2 | `plot` | a quantity changing (derivative, equilibrium concentration) | `x_label`, `y_label`, `curves`: 1–2 × {expr, label}; `marks`: 0–3 × {x, label} |
| 2 | `timeline` | events or stages in order (vaccine response, history) | `events`: 2–6 × {label, time?, icon?} |

Wave 1 covers 7 of the 10 eval topics on its own (boat → labelled_diagram/force, binary search → pipeline, photosynthesis → pipeline, vaccines → pipeline/timeline, sky blue → pipeline, transformer → labelled_diagram, derivative needs `plot`). *My call:* wave 1 first, a quick check on two topics, then wave 2.

### D5. Several kits with variation inside each, plus free objects, to avoid homogenisation
- EcoVid's fixed template made layouts nearly identical (0.963) and cut aesthetics. Code2Video's anchors helped (layout 45.2 → 82.8 with a 6×6 grid), but over-fine or rigid structure hurt (8×8 grid 77.2).
- So: six kits, each laid out according to its slot count and `direction` or `region`, and a scene may use no kit (plain v2) or put free objects next to a kit.
- The eval will measure layout similarity across scenes (D15) so homogenisation is visible.
*Direct evidence of the risk; the mitigation is an inference.*

### D6. Slot validation is strict and happens before compile
A Pydantic model per kit enforces slot counts, required labels and maximum label length. *My call:* labels at most 28 characters and about 4 words; notes at most 60 characters. Spec validation errors go to spec repair, which already works this way. A failed validation never silently degrades into a circle. This follows Reels-RSI's principle that rules should be checks, not prose: "a model may propose, only a check or a person may commit."

### D7. Mandatory labels
- Every kit slot that draws a shape or icon requires a `label`, and validation rejects a missing one.
- For free objects outside kits, a new layout-check defect `unlabelled_object` fires when a visible filled shape or asset has no `label` targeting it and no text inside its box. It is exempt for decorative roles such as background and ground lines, which are marked `role: "decor"` on the action.
- The rule ships with must-fail and must-pass test specs (Reels-RSI L2 pattern).
- Evidence: the handoff diagnosis (unlabelled rectangles); GeoSVG-RL text reward 83.0 vs 62.7 text-in-box when ablated; Code2Video "all labels within 1 grid unit of their objects". *Direct on the defect; analogous on the remedy.*

### D8. Icon library: about 40 vendored Tabler icons (MIT), shown on a filled tile
- Removing Code2Video's asset database cost −30.0 TeachQuiz and −10.9 aesthetics. TeachMaster routes "content requiring photorealistic assets beyond geometric primitives" to an image path. TheoremExplainAgent blames its weakest domain on primitives drawing lab equipment. *Direct (Code2Video ablation).*
- Source: Tabler Icons (MIT, single-stroke, consistent style), vendored as SVG in `backend/assets/icons/` with the licence file. There is no network fetch at runtime. *My call* over Lucide (ISC) because Tabler has the larger science and device set.
- Rendering: the icon is recoloured to the palette and centred on a rounded filled tile with its label below. This prevents Code2Video's "entirely black images that vanish against dark backgrounds" failure.
- The registry maps names to synonyms (`mail`, `letter`, `envelope` → envelope.svg). The prompt lists the available names.
- Unknown icon name: validation error → spec repair. If it is still unknown after repair, the compiler draws a labelled tile with no icon (never a bare circle) and records a warning. The existing 12 assets stay for v1 and v2.
- First set, covering the eval topics plus common science and CS: envelope, mailbox, server, database, laptop, phone, cloud, globe, router/network, lock, key, user, users, building, house, factory, truck, car, boat, plane, sun, leaf, plant, tree, droplet, flame, bolt, battery, plug, magnet, atom, flask, microscope, dna, virus, shield, heart, brain, gear, clock, scale. The list is final at build time.

### D9. Kit choice happens in the SpecCoder call
The SpecCoder prompt gets a kit table (name, use-when, slot schema, one good example per kit). The LLM returns `use_kit` or plain v2 actions. No separate router call (G3). TeachMaster uses a separate routing agent, but its budget is not free-tier. *Inference.*

### D10. Kits own default animation; beats reveal slot items
Each kit has a default reveal: steps appear in order with their connector, callouts appear one by one, and so on. A beat names which items to reveal: `{"op": "reveal", "target": "k1", "items": ["step1","step2"]}`, or `"all"`. Existing `animate`, `indicate` and `wait` ops work on kit child IDs. Timing still comes from beat durations as today; sentence anchors are out of scope.

### D11. A deterministic safe-kit fallback replaces raw-code fallback in the Kits studio
If the spec still fails after spec repair, the Kits studio builds a minimal spec deterministically from the storyboard, with no LLM call: title, a `pipeline` or `labelled_diagram` built from the scene's key terms, and the narration's first sentence as caption. That spec is compiled and rendered.
- Evidence: TeachMaster "replac[es] complex elements with standardized templates to improve production stability" after a retry threshold. In the mail video the raw-code fallback destroyed all layout structure. *Direct (TeachMaster mechanism), inference on fit.*
- The raw-code path (`fallback_coder` → `fixer`) is not wired into the Kits studio. The other studios keep it unchanged.

### D12. Repair stays at spec level; kits shrink what repair touches
Spec repair (120b) already edits the spec, validates it against the schema and recompiles, keeping the best candidate. With kits, most edits change slot values or counts rather than coordinates. Evidence: repair, not perception, caused 13 of 17 degradations (StructCritic). Local edits gained compliance while whole rewrites lost 1.75 pp (VibeVideoAgent). ALGOGEN repairs the trace, not code: pass@1 91.0 → 99.5%. *Inference (no paper compares spec-edit and code-edit repair head-to-head).*

### D13. Kit-internal contact is exempt in the geometry gate
The expansion emits the relations (`inside`, `label`→target, connector endpoints, group/container children) that `layout_checks._exempt_pairs` already understands. A label inside its tile and an arrow touching its step are therefore not overlaps. SGA showed that without exemptions a critic "misinterprets valid overlap as a visual error". OmniManim drops the collision penalty for `inside` pairs. The thresholds already in place stay: clearance 0.2, margin 0.7, font ≥ 20, contrast ≥ 2.5:1. *Direct.*

### D14. A stricter judge, but still advisory
- Unlabelled shapes are caught deterministically by D7, not by the VLM.
- **Relevance checks** ("the frames visually show: <narration claim>") count `uncertain` as fail. Spec checks keep `uncertain` as neutral, because the VLM misreads small detail (VibeVideoAgent downscaling).
- One relevance check per scene is phrased against the kit's content ("the diagram shows <step labels> in order"). It is a narrow binary question, where open VLMs agree with humans 84–88% of the time (SimuScene). Holistic VLM scores correlate with humans at r = −0.17 (ManimAgent).
- The vision loop stays bounded (max 2 attempts, the existing setting). EcoVid found that more than one holistic pass bought only cosmetics.
- The VLM pass rate is **not** used as an eval metric (ManimAgent "evaluator leakage").
- **Not chosen:** swapping the vision model. Nothing measures a Qwen ~27B judge on Manim layout, and the free tier has no stronger option.

### D15. Evaluation: four studios × 10 topics
- Studios: Direct code, Default, Quality v2 and Kits, all on `scripts/topics_eval10.txt` with the existing eval runner.
- Automatic metrics, each reported separately (FrontierVideo: a total can hide a layout subscore of 21.94):
  - render success
  - spec success, and fallback rate (raw code or safe kit)
  - geometric defect rate from the probe (overlap, off-frame, small text, low contrast, unlabelled)
  - repair rounds
  - tokens and wall-clock per video, and Groq rate-limit failures
  - layout similarity across scenes, as pairwise occupancy similarity on a 4×3 grid (EcoVid/SGA style)
- Human check: the user (and a second person if available) labels each scene yes/no for overlap, unlabelled object, off-frame, wrong or missing content, and visual matches narration.
- The research recommends about 30 topics and two annotators with κ. Ten topics is a free-tier compromise. The writeup must say so, and the eval can grow later.

### D16. Code layout
- `app/pipeline/kits/` holds one module per kit (slot model plus an expand function returning v2 actions or emitted code) and `registry.py`.
- `app/pipeline/icons.py` holds the icon registry, and `backend/assets/icons/*.svg` plus `LICENSE-tabler.txt` hold the icons.
- `SpecActionV2` gains `kit`, `slots`, `items` and `role`. `SpecCompilerV2` gains `op_use_kit` and `op_reveal`.
- `app/prompts/spec_coder_kits.py` holds the prompt, and `app/workflow/nodes/spec_coder_kits.py` the node (subclass of spec_coder_v2, `spec_mode` "v2").
- A new `safe_kit_fallback` node, `app/workflow/builtin/kits.json` for the studio (a copy of Quality v2 with spec_coder_kits and safe-kit fallback replacing fallback_coder/fixer), and the `unlabelled_object` check in `layout_checks.py`.
- Tests: one golden expansion test per kit, a probe-based no-defect test per kit at min and max slot counts, mandatory-label must-fail and must-pass specs, the icon fallback, and the safe-kit fallback.

### D17. Kits expand to Manim code, and `spec_json` keeps the compact `use_kit` (resolves the D2/D3 tension)
- `op_use_kit` emits Manim code that builds the kit with `arrange`/`next_to` (D3). It tags every part with its child ID through the compiler's existing `_tag`, so the geometry probe measures each part.
- `spec_json` stores the compact `use_kit` action. A pure helper `kit_outline(action) -> (child_ids, internal_relations, check_texts)` expands a kit without coordinates. `relations_from_spec`, `build_checklist` and spec repair's object-ID guard call it, so all three understand kits without coordinates.
- Free objects still place by `at` or `region`. A free object may also use `relation`/`target` against a kit child ID.

### D18. Spec repair edits the compact `use_kit`, and slot counts may change
- Defects on a child ID (`k1.step2.label`) are reported with their kit and slot path ("kit k1, steps[1].label") so the 120b repairer edits the slot directly.
- The object-ID protection guard treats the kit ID as the protected object. Removing or adding slot items inside a kit is allowed; removing the whole kit is not, unless a defect names it.

### D19. When the safe kit fires and what it is built from
- **Trigger, Kits studio only:** (a) the spec coder fails outright or returns a spec that fails validation, or (b) spec repair runs out of attempts. In the Kits studio, `generate_spec_with` must not drop to raw `generate_code`; it returns a failure that routes to `safe_kit_fallback`. Other studios keep today's behaviour.
- **Content, no LLM call:** a `key_points` layout made of the scene title, up to 3 short lines taken from the narration's sentences (clause-trimmed to ≤ 60 characters), and one icon matched by keyword from the icon registry's synonyms (none if no match). It is deliberately plain, so a viewer still sees the narration's claim rather than generic labels.
- It goes straight to render, skipping `layout_check`, because routing it there would loop it back into spec repair. The eval probe still measures its layout. `vision_checks` runs on it but cannot send it back for repair: a failure is accepted as `gave_up`. Spec repair refuses safe-kit specs, and a second safe-kit visit fails the scene.
- The eval counts it as a **fallback**, separate from failure, and reports the rate (D15).

### D20. New checks are per-studio settings; measurement covers all studios
- `layout_check` gets a param `check_unlabelled` (default off). `vision_checks` gets `relevance_uncertain_fails` (default off). The Kits studio turns both on, so Quality v2 and Default behave exactly as today.
- In the Kits studio, `unlabelled_object` is a **blocking** defect, because labels are the main fix this phase targets.
- The eval computes unlabelled-object counts for **every** studio from the probe output in report-only mode. This keeps the comparison fair without changing how the other studios run.

### D21. Gate between wave 1 and wave 2
After wave 1, run the Kits studio on two topics (boat, binary search). Go on to wave 2 if both of these hold:
- both topics render with no raw-code fallback, and at most one safe-kit scene each;
- the probe reports zero unlabelled objects and a defect rate no worse than Quality v2 on the same topics.

Otherwise stop and bring the frames to the user before building more kits.

## 5. Open items left to the builder
- Exact visual styling per kit (tile radius, palette pairs, arrow style), within the existing palette and the thresholds in D13.
- Whether `force_diagram` reuses the v2 `connect` op or draws free arrows anchored to body sides.
- The final icon list, keeping it to about 40.

## 6. What the evidence does not settle
- No paper compares spec-edit repair and code-edit repair head-to-head (D12 is inference).
- No paper ablates specific primitives or kits in Manim. The kit benefit is inferred from LiveFigure (slides), Co-DSL (3D rooms), LASEV and Code2Video.
- No paper measures a ~27B Qwen VLM as a Manim layout judge.
- Most numbers come from single-version 2026 preprints with self-defined metrics. Spot-check before quoting them in a report.
