# Scene representation and layout for LLM-generated diagrams and educational animations (2025–2026 evidence)

Scope and provenance notes (read first):
- All six papers were fetched as arXiv HTML full text (not abstracts). Long pages were read in two chunks: chars 0–100k, then from 100k. Gaps are noted per paper.
- Text was extracted through a summarizing fetch tool. Numbers and short quoted phrases below come from that extraction. Table values were returned as tables. Treat quote wording as near-verbatim, and spot-check a number against the PDF before citing it externally.
- Paper IDs and versions read:
  - OmniManim, "See Before You Code: Learning Visual Priors and Spatial Grounding for Educational Animation Generation": arXiv 2605.15585v2, page stamp 28 Nov 2026. The v2 title adds "and Spatial Grounding". No code link; "Code and datasets will be made publicly available."
  - SGA: arXiv 2607.18116v2, stamped 10 Sep 2026. Project page https://jhedlp.github.io/projects/sga/
  - Co-DSL: arXiv 2610.15290v1, 11 Oct 2026. Code not yet released.
  - GeoSVG-RL: arXiv 2605.25447v1, 25 May 2026. Code: https://github.com/johnnyZeppelin/GeoSVG-RL
  - LiveFigure: arXiv 2605.23527v1, 22 May 2026. Code: https://github.com/tsinghua-fib-lab/LiveFigure.git
  - EcoVid: arXiv 2611.40472v1, 30 Nov 2026. Code: https://github.com/yuriYanZeXuan/EcoVid
- Nothing below is taken only from an abstract, except one flagged discrepancy in LiveFigure. GitHub repos were not inspected. Cited 2025–2026 follow-ups were not searched separately within the tool budget.

---

## Q1. What intermediate representation sits between the plan and the code, and what do ablations show versus direct code generation?

### Takeaway
Every system that does well puts an explicit, object-keyed geometric layer between the plan and the code. These layers are:
- OmniManim: per-object keyframe boxes.
- GeoSVG-RL: a JSON layout plan with node boxes and connector anchors.
- Co-DSL: a concept-graph solved by a solver.
- SGA and EcoVid: a bounding-box scene record extracted from the code.

In every ablation that tests it, removing that layer hurts layout clearly.

### Cited Findings

**OmniManim (2605.15585)**
- Representation: the plan is a tuple z = (r, s, B), holding the requirement r, a parsed scene s, and sparse keyframe boxes B (Eq. 1, Sec. 3.1). [OmniManim](https://arxiv.org/html/2605.15585)
- B holds "normalized center-size boxes per object at sparse keyframes" (Sec. 3.3).
- A coarse spatial prior P ∈ [0,1]^(4×32×32) has channels for title, figure, equation and annotation. It is supervised with Gaussian heatmaps and used only inside the Vision Agent. [OmniManim](https://arxiv.org/html/2605.15585)
- Scene objects have the fields id, type, content, role and status.
  - Statuses: new, keep, move, disappear.
  - Roles: geometric shape, group, equation, title, vector, annotation, container, main figure, coordinate system, curve. (Supplement) [OmniManim](https://arxiv.org/html/2605.15585)
- Code Agent mapping to Manim coordinates: X = (x_c − 0.5)·W_f and Y = (0.5 − y_c)·H_f, with (W_f, H_f) = (14.22, 8.0). Objects are uniformly scaled to preserve aspect ratio (Sec. 3.2). [OmniManim](https://arxiv.org/html/2605.15585)
- The Code Agent is told: "You must implement that plan rather than freely redesigning object positions." [OmniManim](https://arxiv.org/html/2605.15585)
- Ablation, Table 4 (Qwen3-14B):

  | Variant | R@1 | R@F | OV | LQ | AC |
  |---|---|---|---|---|---|
  | Base only | 0.427 | 0.613 | 0.315 | 0.482 | 0.456 |
  | Base + Vision (agent-only) | 0.714 | 0.864 | 0.695 | 0.815 | 0.717 |
  | Full (+SGCS+FLRPO) | 0.846 | 0.947 | 0.804 | 0.894 | 0.793 |

  - Base-only RS@1 is 0.328 and ELR 0.485.
  - The full model's RS@1 is 0.783, CPR 0.957 and ELR 0.909.
  - The text says removing Vision from the full model drops OV/LQ from 0.804/0.894 to 0.631/0.724. [OmniManim](https://arxiv.org/html/2605.15585)
- Table 1 (EduRequire-500, GPT-5.4 backbone), overlap avoidance OV / layout quality LQ:

  | Method | OV | LQ |
  |---|---|---|
  | Direct LLM | 0.628 | 0.778 |
  | Self-Refine | 0.671 | 0.826 |
  | TheoremExplainAgent | 0.694 | 0.861 |
  | Code2Video | 0.598 | 0.742 |
  | OmniManim | 0.763 | 0.931 |

  - With Qwen3-14B, OmniManim scores 0.804 / 0.894 and Code2Video 0.436 / 0.612. [OmniManim](https://arxiv.org/html/2605.15585)
- Human mean scores (0–100) for OmniManim (agent-only, GPT-5.4) vs GPT-5.4 vs Code2Video: OV 74.1 vs 57.8 vs 42.0; LQ 73.2 vs 65.0 vs 51.9 (Supplement). [OmniManim](https://arxiv.org/html/2605.15585)

**GeoSVG-RL (2605.25447)**
- Representation: a JSON layout plan z with canvas size, node boxes, text assignments, connector endpoints and graph connectivity (Sec. 3.1). [GeoSVG-RL](https://arxiv.org/html/2605.25447)
  - Each node is (id, type, x, y, w, h, s), where s is the label.
  - Each connector gives source and destination IDs plus anchor types such as "left-center" or "bottom-center".
- The paper calls the plan a "geometric contract". Plan-first factorization "mitigates coordinate drift and provides the generator with an explicit geometric contract." [GeoSVG-RL](https://arxiv.org/html/2605.25447)
- Table 2 ablation (AAcc = anchor accuracy, TBR = text-in-box rate, TPVR = text padding violation rate, E-F1 = edge F1, OAR = out-of-canvas area rate):

  | Variant | OAR | AAcc | TBR | TPVR | E-F1 |
  |---|---|---|---|---|---|
  | Base code model, prompt only | 9.8 | 31.7 | 44.6 | 22.8 | 39.2 |
  | Base + plan prompt | 7.4 | 40.5 | 51.8 | 18.6 | 48.5 |
  | SFT without plan | 6.7 | 35.6 | 33.7 | 25.6 | 39.1 |
  | SFT with plan | 5.2 | 43.2 | 39.8 | 19.4 | 47.3 |
  | GeoSVG-RL without plan | 4.9 | 62.4 | 68.5 | 8.7 | 72.9 |
  | GeoSVG-RL full | 2.9 | 78.6 | 83.0 | 3.3 | 90.4 |

  - The paper: "Explicitly planning layouts improves all metrics over prompt-only generation." [GeoSVG-RL](https://arxiv.org/html/2605.25447)

**Co-DSL (2610.15290)**
- Representation: a concept-graph. Nodes are base entities, Group concepts or child concept-graphs. Edges are Relation concepts. The LLM writes a layout program that instantiates the graph (Secs. 3–5). [Co-DSL](https://arxiv.org/html/2610.15290)
- The LLM sees only each concept's class interface (constructor signature and docstring), not its synthesis or verification logic (Sec. 5.1). [Co-DSL](https://arxiv.org/html/2610.15290)
- Ablation, "w/o graph" (the LLM calls concept functions directly): average valid-generation rate falls to 30% (Sec. 6.4, Fig. 7).
  - Adherence drops from 90.5% to 83.5%.
  - Dining validity falls to 38.9%, and violations rise to 6.94 per layout versus 0.03 for full Co-DSL. [Co-DSL](https://arxiv.org/html/2610.15290)
- Ablation, "w/o concepts" (the LLM writes coordinates directly): adherence is 92.2%, but validity is 26.3% for living rooms, 15.0% for bedrooms and 35.0% for dining. In the paper's words, "the LLM can write coordinates that satisfy many requested relations" but the layouts are often invalid. [Co-DSL](https://arxiv.org/html/2610.15290)
- Domain caveat: Co-DSL is evaluated on 3D rooms (living rooms, bedrooms), 2D layered arrangements (top-down dining, front-elevation bookshelves) and 3D chair part assemblies. It does not cover diagrams, slides or UI. [Co-DSL](https://arxiv.org/html/2610.15290)

**LiveFigure (2605.23527)**
- Pipeline: a structural plan S_plan, then a visual blueprint ℬ generated by an image model (Gen_img, Eq. 2), then an executable python-pptx script built from the blueprint plus a skill library (Eq. 4). There is no formal DSL or scene graph. [LiveFigure](https://arxiv.org/html/2605.23527)
- Table 2 ablations:

  | Variant | Executability | Debug turns | VLM score |
  |---|---|---|---|
  | w/o Experience | 40.0% | 3.3 | 6.52 |
  | w/o Skills | 77.3% | 1.6 | 5.47 |
  | w/o Refinement | 83.5% | 0.46 | 6.78 |
  | w/o Visual Prior | 82.3% | 0.55 | 6.81 |
  | Full | 83.5% | 0.53 | 7.28 |

  - Removing Skills gives the largest VLM-score drop. [LiveFigure](https://arxiv.org/html/2605.23527)
- Median edit steps to adoption: Full 8, w/o Skills 31, w/o Experience 20 (Sec. 4.2). [LiveFigure](https://arxiv.org/html/2605.23527)

**SGA (2607.18116)**
- SGA does not change generation; it is a post-hoc verifier. Its representation is a per-object scene-graph record extracted from the generated Manim code. Each record holds a semantic label (Text, Geom, Mark, Deco), centroid, bounding box, source identifier and creation line number. Feedback is "tied to the LLM's own variable names and line numbers." [SGA](https://arxiv.org/html/2607.18116)

**EcoVid (2611.40472)**
- The program P is written directly in the engine (Remotion React, HyperFrames HTML/SVG, or Manim). Executing P at time t yields a structured layout G_t, where each element has an axis-aligned box, a z-index and styling attributes (Sec. 3). There is no separate DSL. [EcoVid](https://arxiv.org/html/2611.40472)
- A "Fixed Runtime Layout Template" was ablated and rejected (Table 7). Layout similarity across topics (Sim., lower is better) jumps:

  | Engine | EcoVid | Fixed template |
  |---|---|---|
  | Remotion | 0.624 | 0.964 |
  | HyperFrames | 0.577 | 0.953 |
  | Manim | 0.466 | 0.963 |

  - AES drops too: Manim 98.6 → 93.8, Remotion 96.8 → 94.4, HyperFrames 96.1 → 91.4.
  - The paper: a fixed template "leads to severe layout homogenization across topics." Under it, "the agent instead defaults to placing a uniform vertical card stack on the left" (App. A.1, App. E Fig. 13). [EcoVid](https://arxiv.org/html/2611.40472)

### Inferences
- Both direct, plan-free arms are clearly worse:
  - OmniManim: Direct LLM 0.628 OV vs 0.763.
  - GeoSVG-RL: prompt-only AAcc 31.7 vs 78.6.
- The effective representations carry per-object geometry (boxes) plus typed relations or anchors. None uses only coarse named regions. AniMind's named regions (left/right/center…) are closest to EcoVid's rejected "fixed runtime layout template". That variant made layouts homogeneous, with similarity around 0.95–0.96, and lowered aesthetic scores. This matches AniMind's "half the frame is empty" symptom, though the evidence is indirect.
- Co-DSL's "w/o concepts" result is a 3D-room result, not a diagram result. It suggests LLM-written raw coordinates satisfy semantics but break physical validity (overlap, bounds). A solver over typed relations fixes this.

### Gaps
- No paper directly compares "declarative scene spec + deterministic compiler" against "LLM writes Manim code" for Manim educational video. OmniManim's planner produces boxes, but the Code Agent is still an LLM writing code.
- The format of LiveFigure's visual blueprint (image vs structured) is not fully specified in the text read.

---

## Q2. How is layout decided, and what are the reported overlap, occlusion and out-of-frame rates and gains?

### Takeaway
Two families exist:
- Layout decided before code: a learned box prior or denoiser (OmniManim), a planner emitting coordinates (GeoSVG-RL), or a solver over relations (Co-DSL).
- The LLM authors positions in code, then deterministic geometry feedback repairs them (SGA, EcoVid).

Both report large drops in defects. Out-of-frame is usually a containment ratio, overlap is an AABB intersection ratio, and true occlusion is rarely measured.

### Cited Findings

**OmniManim**
- A Transformer denoiser predicts keyframe boxes with Td = 16 projected Euler steps, conditioned on object tokens and the prior (Eq. 2, Sec. 3.3).
- Training uses diffusion/flow, box regression, collision, relation, boundary and interpolation losses (Eqs. 4–5). Interpolation is checked at u ∈ {0.25, 0.5, 0.75}.
- The paper concedes that clamping "does not guarantee exact target recovery or full-box containment." [OmniManim](https://arxiv.org/html/2605.15585)
- OV/LQ numbers are in the Q1 tables. Note that OV is a score, not a defect rate. [OmniManim](https://arxiv.org/html/2605.15585)

**GeoSVG-RL**
- The planner "translates these semantic instructions into explicit coordinates" (App. G). The SVG policy then writes code conditioned on the plan (Eq. 1). [GeoSVG-RL](https://arxiv.org/html/2605.25447)
- Out-of-canvas area rate (OAR, lower is better) in Table 1: VFig 3.5, AutoFigure-Edit 2.2, GeoSVG-RL 2.9. GeoSVG-RL is not best on OAR.
- Anchor accuracy (AAcc): VFig 76.6, AutoFigure-Edit 77.4, GeoSVG-RL 78.6.
- Text padding violations (TPVR): 9.6, 6.1 and 3.3 respectively. [GeoSVG-RL](https://arxiv.org/html/2605.25447)

**Co-DSL**
- The Solve procedure repeatedly executes the program and keeps the best scene. It returns the first zero-error scene, or the lowest-error one within budget.
- SolveLocal solves child graphs first and moves each as a rigid unit. Synthesis runs only where Verification fails (Sec. 5.3, Alg. 1).
- Error weighting: base validity failure 2.0, failed concept verification 1.0, unschedulable synthesis 0.5. [Co-DSL](https://arxiv.org/html/2610.15290)
- Physical validity (in bounds, not floating, no intersections) by method:

  | Method | Validity | Adherence |
  |---|---|---|
  | Co-DSL | 95–100% per domain | ~90% avg |
  | PSDL | 63% | 83% |
  | Holodeck | (lower validity) | 19% (19.4%) |
  | Co-DSL, challenge set | 97% | 78% |
  | PSDL, challenge set | 37% | — |

  - Holodeck's bedroom and dining validity is 22.5% (Sec. 6.3).
  - In a perceptual study of 180 responses from 9 participants, raters picked Co-DSL over PSDL 76% of the time, excluding ties. [Co-DSL](https://arxiv.org/html/2610.15290)

**EcoVid**
- The coding agent chooses positions with "prompt-level layout guidance", backed by geometry-aware feedback (App. A.1 item 3). [EcoVid](https://arxiv.org/html/2611.40472)
- Static-frame defect rate (Def. = share of rest frames with any spatial defect, App. F.4), Agent-VLM baseline → EcoVid (Table 2):
  - Remotion: 28.7% → 5.8%
  - HyperFrames: 18.2% → 6.8%
  - Manim: 15.4% → 2.8% [EcoVid](https://arxiv.org/html/2611.40472)

**SGA**
- SGA reports MVQS, not defect rates. Code2Video + GPT-5.1 goes from 62.97 (RAW) to 73.11 (SGA), versus 64.54 for a VLM Critic (Table 1).
- TheoremExplainAgent + Gemini 3.0 Flash: 63.67 → 67.14.
- Spatial sub-score S_sp (Table 11): GPT-5.1 69.9→79.8, GPT-5 mini 73.1→76.0, Gemini 78.0→82.6, Claude 4.6 Sonnet 72.8→75.3. The mean ΔS_sp is +5.0. [SGA](https://arxiv.org/html/2607.18116)
- Human frame-level preference: SGA beats RAW in 84.4% of comparisons and the VLM Critic in 65.0%. On the overlap criterion, the figures are 93.3% and 56.7%.
- Video-level overall preference is much flatter: SGA 38.5%, VLM Critic 26.0%, RAW 24.0%. [SGA](https://arxiv.org/html/2607.18116)

**LiveFigure**
- Layout comes from retrieved reference figures (top-k via Qwen3-Embedding) analyzed by a VLM. Skills let the model state "component A should be connected to component B with a polyline arrow" without computing coordinates (Sec. 3.1–3.2).
- No overlap or out-of-frame rates are reported. [LiveFigure](https://arxiv.org/html/2605.23527)

### Inferences
- The gains come from measuring geometry per object and feeding it back or optimizing it. Fixing coordinates from a template does not produce them.
- AniMind's AABB/spiral search is a weak, local version of Co-DSL's solver. It has no relation verification, no hierarchy and no "error" objective for frame coverage.
- Co-DSL itself names a missing coverage objective: "no objective rewards spatial coverage", which produced sparse bedrooms. This mirrors AniMind's half-empty frames.

### Gaps
- No paper reports a separate true-occlusion rate.
  - OmniManim's OV is "cross-color box overlap rather than the true occlusion area".
  - Its edge penalty "measures contact with the edge band, not content that has already left the frame".
- No per-defect-type breakdown (overlap vs off-frame vs text) is available for EcoVid. Only aggregate Def. is reported.

---

## Q3. How are relationships such as "arrow attached to object" and "label next to object" expressed and enforced?

### Takeaway
Only GeoSVG-RL and LiveFigure treat connectors as anchored to objects:
- GeoSVG-RL: source and destination IDs plus a named anchor side, rewarded by an anchor-distance metric.
- LiveFigure: native PPTX connectors glued to shape anchors.

Labels are handled as containment (text inside its box) or by code-level relative placement (Manim `.next_to()`). None of the Manim papers define an explicit arrow-attachment check.

### Cited Findings

**GeoSVG-RL**
- Connectors carry source and destination node IDs plus anchor types such as "left-center" or "bottom-center" (Sec. 3.1). [GeoSVG-RL](https://arxiv.org/html/2605.25447)
- Anchor reward (Eq. 7): accuracy is I[‖â − a‖₂ ≤ τ] with τ = 12 px, and the error term is normalized by d_k, the node-box diagonal. [GeoSVG-RL](https://arxiv.org/html/2605.25447)
- Text-in-box (Eq. 8): I[T̂_j ⊆ B_j]. [GeoSVG-RL](https://arxiv.org/html/2605.25447)
- Ablating the anchor reward drops AAcc from 78.6 to 61.5 and raises AEE from 0.096 to 0.162. Ablating the text reward drops TBR from 83.0 to 62.7 and raises TPVR from 3.3 to 12.4 (Table 8). [GeoSVG-RL](https://arxiv.org/html/2605.25447)

**LiveFigure**
- Connectors are "dynamic PowerPoint connectors attached to shape anchors". Moving a shape reroutes its arrows (App. B.5). [LiveFigure](https://arxiv.org/html/2605.23527)
- Negative constraints:
  - "NEVER use slide.shapes.add_shape(MSO_SHAPE.LINE, ...) directly; use add_connector instead."
  - "Pass Shape or Picture objects to connector functions, not their names."
  - "Do not calculate connection indices manually; the skills handle routing." (Sec. 3.2, appendix prompts) [LiveFigure](https://arxiv.org/html/2605.23527)
- The critic lists connector failures: arrows crossing through text boxes or shapes (treated as a severe error) and arrows attached to the wrong side of nodes.
- Known limitation: in dense diagrams the "obstacle-avoidance routing algorithm occasionally fails", and lines cut through text (App. B.7). [LiveFigure](https://arxiv.org/html/2605.23527)

**OmniManim**
- Relation predicates are limited to left_of, above and inside. "Below" is expressed by reversing the IDs.
- Per-pair permitted overlap m_ij = 0 when a relation allows containment, intersection or layering.
- "An inside relation removes the generic collision penalty for that pair but retains containment checks."
- Arrows and labels are not given attachment semantics. Arrows appear only as the "vector" role and in examples ("paired force arrows", "flux arrows"). [OmniManim](https://arxiv.org/html/2605.15585)

**SGA**
- Has no explicit attachment check. "Annotation pointers (P2)", "decorative enclosures (P1)", "explicit centering calls (P3)", "container geometries (P4)" and "mathematical braces (P5)" are detected by static analysis. They are suppressed as intentional overlaps, not as violations (Sec. 3.3).
- Repairs adjust ".next_to()" parameters, preserving chained relative placement. Labels are matched to MathTex identifiers only by substring.
- Without these suppressions, a VLM critic "misinterprets valid overlap as a visual error". On intentional-overlap trials (Table 10), its readability falls to 3.82 and 3.64, versus SGA 5.82 and 6.27 and RAW 5.91 and 6.09. [SGA](https://arxiv.org/html/2607.18116)

**Co-DSL**
- Relations are executable classes, for example Surround, Supporting, ToRight, Near, Centered and Aligned. Each has Synthesis() and Verification() (Sec. 3). These are the closest analogue to "label next to X" as a checkable, solvable constraint. [Co-DSL](https://arxiv.org/html/2610.15290)

**EcoVid**
- Does not describe arrow or connector handling. It notes that diagram-dense topics include directional arrows and region labels, and that label collisions near boundaries were a failure mode for screenshot-based methods. [EcoVid](https://arxiv.org/html/2611.40472)

### Inferences
- AniMind's "connect" op detaches arrows because it is resolved once to coordinates. It is not bound to object IDs and anchor sides.
- The evidence supports making connectors reference object IDs plus an anchor, re-resolved after every placement and move. GeoSVG-RL's anchor types, LiveFigure's glued connectors and Manim's own anchor-tracking idioms all work this way.
- An overlap checker must also exempt intended contact (arrow touching a target, label inside a container, a brace on a formula). SGA's P1–P5 and OmniManim's m_ij show that without this, checkers push attached elements apart.

### Gaps
- No paper reports a metric for "label adjacent to its referent", such as label-to-target distance. GeoSVG-RL's padding rule (p = 6 px) concerns text inside boxes, not external labels.

---

## Q4. What geometric checks are used (formulas, thresholds), when do they run, and how much do they reduce defects?

### Takeaway
Checks are cheap AABB computations on a symbolic layout, run before pixel rendering:
- SGA: partial AST execution.
- EcoVid: a dry-run layout probe at 8 Hz.
- GeoSVG-RL: headless-browser getBBox.

They beat VLM screenshot critics on both recall and cost. A bounded VLM pass is often kept only for holistic issues afterwards.

### Cited Findings

**SGA**
- Overlap: AABB intersection, with x_min/max = c_x ± w/2 and similarly for y. A conflict is registered when the intersection exceeds ε, which defaults to 0.
- Severity: High above 0.30 coverage, Medium above 0.10, Low otherwise. Coverage is computed against both boxes' areas.
- Fix size: the "Minimum Separation Vector (MSV)", the shortest axis-aligned displacement that brings overlap to ε or below.
- Out-of-frame: the fraction of objects inside the viewport [−W/2, W/2] × [−H/2, H/2].
- Legibility: the fraction of objects above a minimum scale δ, default 0.15 units.
- Density: coverage within a band of 0.10–0.35, with occupancy measured on a 4×3 grid.
- Temporal filter: K = 11 frames are sampled. Overlaps at resting frames t ∈ {0,1} count as persistent; mid-motion overlaps are ignored as transient. [SGA](https://arxiv.org/html/2607.18116)
- Timing: SGA runs before render, through partial execution of the code. Each `construct()` statement is wrapped in try-except. Symbolic extraction takes under 5 s, versus 30–90 s per render pass (Sec. 4.5).
- Patching:
  - Patches use a "±5 line source context window" and "constrains the LLM to localized edits without global script regeneration".
  - Patches are "validated via AST parsing, with failed parses triggering rollback".
  - Fix types: repositioning to safe regions, `.shift()`, rescaling for high-severity occlusion, temporal corrections inserted before `self.play()`, and `.next_to()` parameter adjustment. [SGA](https://arxiv.org/html/2607.18116)
- Why not a VLM critic alone: it "operates in pixel space, requires expensive full-video rendering, and produces coarse, non-deterministic feedback". "Perceptual critics remain largely insensitive to geometric inconsistencies" (Intro, Sec. 4.1).
- Scene completion: SGA completes 1,127 of 1,127 scenes (Table 6). [SGA](https://arxiv.org/html/2607.18116)

**EcoVid**
- Eq. 3: ρ_ov(i,j,t) = |B_i(t) ∩ B_j(t)| / min(|B_i(t)|, |B_j(t)|), flagged above τ_ov. The value of τ_ov was not found.
- Eq. 4: ρ_out(i,t) = |B_i(t) ∖ Ω| / |B_i(t)|, flagged when greater than 0. [EcoVid](https://arxiv.org/html/2611.40472)
- Manim thresholds (App. F):
  - Canvas 14.2 × 8 units.
  - Minimum clearance 0.2 units.
  - Canvas margin 0.7 units (|x| ≤ 6.4, |y| ≤ 3.3).
  - font_size ≥ 20.
  - Text-to-background contrast ≥ 2.5:1.
- Remotion uses clearance 16 px, margin 60 px and minimum font 24 px at 1280×720. HyperFrames uses 24 px, 90 px and 36 px at 1920×1080. [EcoVid](https://arxiv.org/html/2611.40472)
- Timing: checks run "prior to rendering video frames" and "without rasterizing pixels". The layout is sampled at 8 Hz (478 checks, about 2.1 s).
- Contiguous violations are merged and mapped to sentence anchors. Feedback is a "compact residual listing the colliding elements, offending anchors, and correction offsets without vision-token cost."
- After the checks pass, one nine-frame contact-sheet review allows "at most one holistic revision" (Sec. 4.2, App. A.1). [EcoVid](https://arxiv.org/html/2611.40472)
- Impact (Table 3, Remotion), without vs with geometry-aware feedback:
  - Def.: 28.7% vs 5.8%
  - AES: 88.4 vs 96.8
  - Calls: 29.7 vs 13.3
  - Tokens: 806K vs 243K
  - Cost: $0.39 vs $0.28 [EcoVid](https://arxiv.org/html/2611.40472)
- Table 4: 94.1% defect recall at 8 Hz versus 34.2% for VLM screenshot stills. The defect rate is 5.8% at 8 Hz and 5.6% at 15 Hz, a diminishing return. [EcoVid](https://arxiv.org/html/2611.40472)

**OmniManim**
- Collision penalty: ρ(b, b′) = [IoU(b, b′) − τ_coll]₊. The value of τ_coll was not found.
- Deployment validity thresholds: L_coll ≤ 0.02, L_rel ≤ 0.15, L_bound ≤ 0.01. Flagged start, mid and end keyframes go to a VLM; FAIL triggers one repair attempt, while PASS and INTENTIONAL keep the output.
- The CV metric uses an overlap candidate threshold r_ij ≥ 0.08.
- LQ = 1 − mean(0.7·D_t + 0.3·E_t), where D_t is crowding on a 6×8 grid (cell threshold 0.02) and E_t is foreground within a 2% edge band. [OmniManim](https://arxiv.org/html/2605.15585)

**GeoSVG-RL**
- The verifier renders SVG through headless Chromium and reads text boxes with getBBox() and getBoundingClientRect(). It also parses the XML with lxml. A generation is valid only if it "successfully renders within a 5-second timeout."
- Rule terms:
  - Fit: R_fit = I[B_all ⊆ C].
  - Overflow: −Area(B_all∖C)/(Area(B_all)+ε).
  - Padding: p = 6 px.
  - Anchor: τ = 12 px.
- Reward weights: exec 1.00, fit 0.60, overflow 0.50, anchor 1.20, text 1.10, padding 0.50, graph 0.90, clean 0.30. [GeoSVG-RL](https://arxiv.org/html/2605.25447)
- A verifier that only parses the XML, without measuring rendered text, is worse: TBR 65.4 vs 83.0 and TPVR 11.2 vs 3.3 (Table 2). Real text extents matter. [GeoSVG-RL](https://arxiv.org/html/2605.25447)

**LiveFigure**
- Has no geometric formulas. A VLM critic reviews the rendered snapshot and returns "[CATEGORY] Issue -> Actionable Fix", with categories BOUNDARIES, CONNECTORS, TEXT, ALIGNMENT and STYLE (Sec. 3.3, appendix). [LiveFigure](https://arxiv.org/html/2605.23527)

### Inferences
- AniMind estimates bounding boxes before rendering. GeoSVG-RL's XML-only versus browser-measured gap (TBR 65.4 vs 83.0) suggests estimated text and equation extents are a real error source. Measuring actual mobject bounds in a dry-run, as SGA and EcoVid do on Manim objects, should be more reliable.
- EcoVid's Manim numbers (margin 0.7, clearance 0.2, font_size ≥ 20, contrast ≥ 2.5:1) are directly reusable thresholds for a Manim-targeting compiler.

### Gaps
- Numeric values of τ_ov (EcoVid) and τ_coll (OmniManim) were not found.
- SGA has no component ablation (semantic filter, temporal filter, fix types).
- OmniManim's VLM repair counts and success rates were not found in the text read.

---

## Q5. What primitive vocabulary do DSL-based systems need to draw science diagrams well?

### Takeaway
The systems that render good diagrams rely on four groups of primitives. These are exactly the groups AniMind's outline-only, single-"scale" vocabulary lacks.
- Sized and filled boxes (x, y, w, h).
- Containers or backgrounds that group children.
- Connectors bound to object IDs and anchor sides.
- Text constrained inside or relative to a box.
- Plus relational placement (Near, ToRight, Aligned, Surround, inside) and grouping.

### Cited Findings
- **GeoSVG-RL**
  - Nodes carry explicit x, y, w, h and a label. Connectors carry source and destination IDs and anchors.
  - SVG primitives named: rect, text, path, line/polyline. Canvas 800 × 600 px, with 12–20 px Arial text.
  - A cleanliness reward favors "semantic primitives" over all elements (Eq. 11). Ablating it drops Clean from 91.8 to 83.6. [GeoSVG-RL](https://arxiv.org/html/2605.25447)
- **LiveFigure**
  - Skill library: `add_container` (title, fill default F5F5F5, stroke default CCCCCC, alpha; 0.1–0.3 suggested for subtle backgrounds), `add_block` and `add_connector`.
  - Constraints: "Shapes must call fill.solid() before setting the fill color", and lines must use add_connector. Suggested line width is 1.5–2.0 pt, with Medium or Small arrowheads.
  - Removing the skills lowers the VLM score from 7.28 to 5.47 (Table 2). [LiveFigure](https://arxiv.org/html/2605.23527)
- **OmniManim**
  - Roles include container, group, vector, annotation, coordinate system, curve, equation and title.
  - Relations: left_of, above, inside.
  - Code primitives: Text, MathTex, VGroup, Axes and geometric primitives. [OmniManim](https://arxiv.org/html/2605.15585)
- **Co-DSL**
  - Two concept types: Relation (Opposite, Above, Surround, LookAt, ToRight, Near, Centered, Aligned, Supporting) and Group (CornerBedGroup, RectTableLayout, CircularTableLayout).
  - Hierarchy: "a Group concept can collect several entities into a reusable group that later concepts treat as one unit."
  - Ablation, w/o hierarchy: solved rate 73% vs 81% for full Co-DSL, error 1.02 vs 0.28 (Table 1).
  - Missing-vocabulary failures: "the concept library has no concept for navigation or clearance", and "no objective rewards spatial coverage". [Co-DSL](https://arxiv.org/html/2610.15290)
- **SGA's intentional-overlap patterns** name the diagram idioms a checker must recognize: decorative enclosures, annotation pointers, centering, container geometries and braces (P1–P5). [SGA](https://arxiv.org/html/2607.18116)

### Inferences
Mapping AniMind's failures to the evidence:

| AniMind failure | Supporting evidence | Primitive needed |
|---|---|---|
| Wireframe shapes | LiveFigure fill skills, containers | Filled shapes with fill colour and opacity |
| No w/h rectangles | GeoSVG-RL nodes (x, y, w, h) | Sized rectangles and other w/h primitives |
| No lines or polygons | GeoSVG-RL path/polyline | Lines, polylines, polygons |
| Detached arrows | GeoSVG-RL anchors, LiveFigure connectors | Connectors bound to object ID + anchor |
| Overlapping labels | Co-DSL/OmniManim relations, GeoSVG-RL text-in-box | Relative placement (below/next_to/inside) with measured text bounds |

- A container or group primitive lets a layout solve sub-scenes first and move them as units, as in Co-DSL's SolveLocal. AniMind does not have one.

### Gaps
- No paper reports a controlled ablation of a specific missing primitive (for example fill vs no fill) on diagram quality. The evidence for each primitive is design-level, not causal.

---

## Q6. Does a constrained DSL plus compiler beat raw code generation for visual quality, or the reverse?

### Takeaway
The evidence favors explicit structured geometry plus verification over unconstrained code generation:
- GeoSVG-RL: plan vs no plan.
- Co-DSL: concept-graph plus solver vs direct coordinates.
- OmniManim: planned boxes vs Direct LLM.

There is a counter-signal. Rigid templates homogenize layouts (EcoVid), and Co-DSL's direct-coordinate arm had slightly higher adherence. Structure should express relations and bind objects, not fix slots.

### Cited Findings
- **GeoSVG-RL** (Table 2): prompt-only code AAcc 31.7, E-F1 39.2, OAR 9.8. Adding a plan prompt alone gives 40.5, 48.5 and 7.4. The full model with plan gives 78.6, 90.4 and 2.9. [GeoSVG-RL](https://arxiv.org/html/2605.25447)
- **Co-DSL**:
  - Without concepts (raw LLM coordinates): validity 15.0–35.0%, adherence 92.2%.
  - With concept-graph plus solver: validity 95–100%, adherence about 90%.
  - Without the graph: valid rate 30%.
  - Without verification: solved rate 13% vs 81%. Without LLM correction: 35%. Without solver repair: 48% (Table 1). [Co-DSL](https://arxiv.org/html/2610.15290)
- **OmniManim**: Direct LLM (GPT-5.4) OV 0.628 / LQ 0.778 vs OmniManim 0.763 / 0.931 (Table 1). [OmniManim](https://arxiv.org/html/2605.15585)
- **EcoVid counter-signal**: a fixed runtime layout template lowered AES (Manim 98.6 → 93.8) and made layouts near-identical (Sim. 0.963). Raw engine code plus deterministic geometry feedback gave Manim a Def. of 2.8% (Tables 2, 7). [EcoVid](https://arxiv.org/html/2611.40472)
- **SGA**: raw code plus deterministic post-hoc verification raises MVQS for both Code2Video and TheoremExplainAgent. In human frame preference, SGA beats RAW 84.4% of the time, but at video level the overall preference is only 38.5% vs 24.0% (Tables 1, 4; human study). [SGA](https://arxiv.org/html/2607.18116)
- **LiveFigure**: high-level skills on top of code (an API-level constraint) give a better VLM score (7.28) than the version without skills (5.47). The skills include connectors that cannot detach. [LiveFigure](https://arxiv.org/html/2605.23527)

### Inferences
- "DSL vs raw code" is the wrong axis. What wins in these papers is:
  1. Per-object geometry that can be measured (real bounds).
  2. Relations and connectors bound to object IDs.
  3. A deterministic check-and-repair loop before render.
- A declarative spec plus compiler like AniMind's is compatible with all three. It currently lacks:
  - measured bounds, since it uses estimates;
  - bound connectors;
  - a relation vocabulary richer than regions;
  - any coverage or spread objective.
- Region-grid placement risks the homogenization EcoVid measured.

### Gaps
- No study holds content fixed and compares a deterministic DSL compiler for Manim against LLM-authored Manim code on overlap or off-frame rates. The closest analogues are SVG (GeoSVG-RL) and 3D scenes (Co-DSL).
- The LiveFigure abstract cites a 60% win rate versus Nano Banana, while Sec. 4.5 reports 69% vs Nano Banana and 60% vs gpt-image-1.5. This is unresolved; the abstract figure may be a typo. [LiveFigure](https://arxiv.org/html/2605.23527)
