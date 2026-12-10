# Code-rendered explainer video pipelines: architectures and what drives visual quality

Scope and sourcing notes (read first):
- All seven papers were read in full from their arXiv HTML pages (https://arxiv.org/html/<id>), including appendices and prompts where present. Every page fetched successfully. Math in the HTML was recovered from the MathML alt-text, so numbers quoted below are the paper's own.
- Short names: **C2V** = Code2Video (2510.01174); **TM** = TeachMaster (2601.04204); **LASEV** (2602.11790); **EcoVid** (2611.40472); **PSA** = PhysicsSolutionAgent (2601.13453); **TEA** = TheoremExplainAgent (2502.19400); **L2M** = LLM2Manim (2604.05266).
- "[abstract-only]" marks a fact that appears only in the abstract and not in the body.
- EcoVid (Nov 2026) is the most recent paper and the only one that tests on three rendering engines. Its baselines and model names (Qwen3.8-Max-Medium, GPT-5.6, Claude-Opus-5.5, etc.) are as the paper reports them. Its AES and M-KC metrics are its own definitions, and both penalize the layout-defect rate that its own verifier optimizes (see Q8).
- How the system under review ("AniMind") works, for comparison: Researcher → Writer → Director → Producer storyboard; per scene: TTS → SpecCoder (declarative spec) → deterministic compiler → Manim; fallback to raw LLM codegen, then a Fixer (≤5 tries); vision-LLM QA on 3 frames → Fixer on rejection. Observed failures: the QA rejects wireframe shapes, missing elements and misplaced arrows; the Fixer then breaks the syntax.

---

## Q1. Pipeline structure: which agents exist, what each produces, and where layout and visual decisions are made

### Takeaway
Every system splits planning (storyboard or script) from code generation, but they differ sharply in where layout is decided. C2V fixes layout with a code-level anchor grid that every agent shares. LASEV and TM move layout and style into templates and deterministic agents. EcoVid gives layout to the LLM, guided by prompt-level panel rules and checked by a deterministic geometry verifier. TEA, PSA and L2M leave layout to free-form LLM code plus natural-language layout hints, and these are the systems whose authors report persistent overlap and misalignment.

### Cited Findings
**Code2Video (Planner → Coder → Critic)**
- Three agents: "(i) Planner structures topics into storyboards with reference assets, (ii) Coder translates each section into executable Manim code using parallel synthesis and an effective debugging, and (iii) Critic refines rendered videos through a novel visual prompt and VideoLLM feedback to ensure spatial coherence and educational clarity" (§4 Overview) — [C2V](https://arxiv.org/html/2510.01174)
- The Planner works in two stages. Outline generation produces sections with id, title, content summary and examples, and is audience-aware. Storyboard construction gives each section a "title, lecture lines, and corresponding animations" (§4.1) — [C2V](https://arxiv.org/html/2510.01174)
- Storyboard prompt rules: key sections use "up to 5 lecture lines along with their corresponding 5 animations"; other sections use 3 and 3. The background is fixed at #000000, colors are given as hex, and "Avoid coordinate axes unless absolutely necessary" (App. A.2.5) — [C2V](https://arxiv.org/html/2510.01174)
- Layout is fixed by a shared base class. `TeachingScene.setup_layout` puts the title at the top edge and left-side lecture bullets (`to_edge(LEFT)`), and defines a 6×6 grid A1–F6 on the right side with `x = 0.5 + j*1`, `y = 2.2 - i*1`. Helpers are `place_at_grid(obj,'B2',scale_factor)` and `place_in_area(obj,'A1','C3',scale_factor)`. "Each section's code inherits this mapping code as a base class, ensuring consistent object placement across the video" (App. A.2.7) — [C2V](https://arxiv.org/html/2510.01174)
- The Coder prompt makes the grid mandatory: "NEVER use .to_edge(), .move_to(), or manual positioning!"; "All labels must be positioned within 1 grid unit of their corresponding objects"; "Avoid 3D functions, complex panels, or external dependencies"; lecture lines may only change color (App. A.2.8) — [C2V](https://arxiv.org/html/2510.01174)
- The Critic keeps "an occupancy table that records each element's assigned anchors (point or region), scaling factor, and corresponding code lines". This makes assets "indexable" (a visual issue can be traced back to its code line) and "reveals available anchors, enabling conflict-free reallocation". It detects "overlapping elements within a cell, lecture lines occluded by animations, and large unused regions creating visual imbalance" (§4.3) — [C2V](https://arxiv.org/html/2510.01174)
- The Critic's refinement prompt asks the VideoLLM for JSON `{problem, solution}` pairs with "Specific code fix using grid positioning methods". The fix hierarchy is "Primary relocation: Move conflicting elements to empty grid positions; Secondary adjustments: Scale…; Proximity restoration…", plus "Asset Protection: Keep ALL existing PNG assets - only adjust size and position" (App. A.2.9) — [C2V](https://arxiv.org/html/2510.01174)

**TeachMaster (content planning → presentation generation → quality validation)**
- A composition agent cascades "semantic skeletonization, content expansion and length refinement" to fit the target duration. A pagination agent (Chain-of-Agents) then splits the manuscript into page units (§2.1) — [TM](https://arxiv.org/html/2601.04204)
- "a routing agent selects the optimal synthesis path for each blueprint… abstract logic is compiled by a standard coding agent, content requiring photorealistic assets beyond geometric primitives triggers an image-enhanced coding agent to integrate synthesized images as programmable objects" (§2.2) — [TM](https://arxiv.org/html/2601.04204)
- The narration agent conditions on the page, the previous script and **the visual code** ("T_i = F_narr(P_i, T_{i-1}, C_i)"), so the narration is written after and against the code (§2.2) — [TM](https://arxiv.org/html/2601.04204)
- Three quality-validation agents: debugging, synchronization and layout. "The layout agent… first detects overlaps, computes optimal coordinates via a heuristic scanning order, and subsequently executes code-level adjustments" (§2.3). Layout repair is geometric and algorithmic, not VLM-driven. A human-in-the-loop layer offers "Interactive Refinement" (natural-language code edits) and "Direct Code Editing" — [TM](https://arxiv.org/html/2601.04204)

**LASEV (Orchestrator + Solution / Illustration / Narration agents)**
- "the central Orchestrating Agent decomposes high-level instructional objectives into executable subtasks, dispatches them to role-specialized working agents, and aggregates validated outputs through a shared production state" (§1) — [LASEV](https://arxiv.org/html/2602.11790)
- The output is an "Executable Video Script" (EVS) triple: pedagogical content, narration, and alignment & orchestration. The alignment part "is not produced by any working agent: it is derived globally by the orchestrator" and covers "(i) temporal mapping… (ii) style constraints (fonts, layout, transitions), which are mainly predefined in templates, and (iii) scene evolution logic" (§3.2, §4.2) — [LASEV](https://arxiv.org/html/2602.11790)
- The Illustration Agent is **optional**: the orchestrator "decides whether optional illustration is beneficial" (§4.2). "Templates define global visual identity and expose controllable slots"; "if [illustration] is present, executable animation clips are inserted with synchronized triggers" (§4.4) — [LASEV](https://arxiv.org/html/2602.11790)

**EcoVid (single coding agent inside a deterministic harness)**
- "the coding agent translates a topic brief into a narration script with symbolic sentence anchors in Turn 1. After passing a pre-TTS syntax gate, it authors the executable carrier program in Turn 2" (§4). The harness owns timing binding, geometry checks, rendering and context compaction — [EcoVid](https://arxiv.org/html/2611.40472)
- Layout comes from prompt-level rules plus a verifier. The Manim system prompt requires "a two-panel coordinate layout: a left presentation panel (x∈[-6.4,-0.8]…) and a right diagram stage (x∈[-0.4,6.4]…)"; "co-visible Mobjects must keep at least 0.2 units clearance, a 0.7-unit frame margin (|x|≤6.4, |y|≤3.3), and font_size >= 20"; "luminance contrast ≥2.5:1"; "keep at most four text blocks visible simultaneously and pair each sentence with a geometric animation or highlight"; "Explicitly FadeOut or remove superseded Mobjects before introducing replacement content in the same coordinate region" (App. F.3) — [EcoVid](https://arxiv.org/html/2611.40472)

**TheoremExplainAgent (planner + coder)**
- "the planner agent… creates a high-level video plan… multiple scenes… then refines the details of each scene, breaking them down into smaller components that define the specific visual elements, animations, and transitions needed. These detailed scene descriptions are then passed to the coding agent" (§3.2) — [TEA](https://arxiv.org/html/2502.19400)
- Layout appears only as text. The scene plan includes "Scene Layout: Detailed description of the spatial layout concept. Consider safe area margins and minimum spacing between objects". The code prompt asks the model to "rigorously validate all spatial positioning… If any potential constraint violation is detected, generate a comment in the code highlighting the issue for manual review" (App. D.3 prompt templates) — [TEA](https://arxiv.org/html/2502.19400)

**PhysicsSolutionAgent**
- Five stages: Solution agent (JSON step-by-step solution) → PlannerAgent (JSON scenes with title, purpose, visual description, narration) → RAG-enhanced CodingAgent → per-scene execution with error correction → screenshot-driven VLM refinement (§3.1–3.5) — [PSA](https://arxiv.org/html/2601.13453)
- The planner prompt adds a "Scene Layout" field ("Ensure minimum spacing between elements") and caps narration at "20-40 words max per scene" (Appendix prompts) — [PSA](https://arxiv.org/html/2601.13453)

**LLM2Manim (human-in-the-loop, single LLM)**
- Flow: "User Interaction → Content Planning → Parallel Processing → Scene Assembly → Final Output". The plan has slots for "(1) scene goals, (2) a symbol list with units and assumptions, (3) short narration cues, (4) storyboard frames, and (5) code constraints (layout and timing)" (§II, §II-A, Fig. 4) — [L2M](https://arxiv.org/html/2604.05266)
- Code prompt inputs include "Primitives", "Layout hints" and "Timing marks" (Fig. 6). Safeguards: "structured prompting, low-temperature decoding for code generation, restricted primitive operations, and a curated set of regression test scenes" (§II-D) — [L2M](https://arxiv.org/html/2604.05266)
- Layout is fixed by hand: Fig. 2 "shows a common layout issue (text and figure overlap), so we fix it by a quick human edit" (§II) — [L2M](https://arxiv.org/html/2604.05266)

### Inferences
- The best-measured layout gains come from systems where **layout is a structured, machine-checkable object**: C2V's grid plus occupancy table, TM's overlap detection with coordinate search, and EcoVid's bounding-box verifier. Systems where layout lives only in prose prompts (TEA, PSA, L2M) all report residual overlap and misalignment.
- AniMind's Director decides visuals at storyboard level, but nothing like an occupancy table or anchor map runs through the pipeline. The SpecCoder spec could carry one. When the spec path fails and the system falls back to raw codegen, all layout structure is lost.

### Gaps
- TM gives no prompts, no layout-agent details beyond Eq. 9, and no value for its retry threshold τ.
- LASEV publishes no template examples and does not say what share of videos include the optional Manim illustration.

---

## Q2. What the code-generation unit is: the whole scene at once, or per beat/section with incremental rendering

### Takeaway
No paper renders one beat at a time inside a scene. The common unit is the section or scene: C2V sections, TEA and PSA scenes, TM pages, and L2M scenes of 60–120 s. Fine-grained structure is imposed inside that unit through per-lecture-line code blocks (C2V) or per-sentence timing anchors (EcoVid). EcoVid writes the whole program in one turn but is checked at 8 Hz across every sentence anchor before any pixels are rendered. C2V repairs at line scope, then block scope, then by regenerating the section.

### Cited Findings
- C2V: "each section is synthesized and fixed independently… conditioned on its storyboard and shared assets" (§4.2(i)). Inside a section the Coder must mark blocks with `# === Animation for Lecture Line 1 ===` (App. A.2.8) — [C2V](https://arxiv.org/html/2510.01174)
- C2V ScopeRefine: "(a) Line scope: isolate the error line plus immediate context… attempt up to [K1] local fixes. (b) Block scope: if unresolved, expand to the lecture-line block with up to [K2] repair attempts. (c) Global scope: as a last resort, regenerate the full section" (§4.2(ii)). The K values are symbols in the HTML; no numbers are given — [C2V](https://arxiv.org/html/2510.01174)
- C2V efficiency ablation (Table 7, GPT-4.1): full system 15.4 min / 30.8K tokens. w/o parallel: 86.6 min (5.6×). w/o SR with Retry (regenerate the section on any error): 42.9 min (2.8×) / 49.8K tokens (1.6×). w/o SR with full-code Debug (whole code + error log): 39.2 min (2.5×) / 42.1K (1.4×). w/o parallel & SR: 149.8 min (9.7×) / 52.6K. "end-to-end Manim code production for a single educational video… can exceed two hours" without parallelism (§4.2) — [C2V](https://arxiv.org/html/2510.01174)
- TEA: "the coding agent translates each scene's specifications into executable Manim scripts" (§3.2). Success is defined as "the percentage of theorems for which all constituent scenes are successfully rendered" (§4) — [TEA](https://arxiv.org/html/2502.19400)
- PSA: "The generated Manim script is executed on a per-scene basis using a subprocess"; the CodingAgent outputs "a complete Python script that includes all necessary Manim classes" with one class per scene (§3.3–3.4; App. prompt: "Each scene should be a separate class inheriting from VoiceoverScene") — [PSA](https://arxiv.org/html/2601.13453)
- TM renders "each page into a video segment and merges it with the narration audio" (§2.3, Eq. 11) — [TM](https://arxiv.org/html/2601.04204)
- L2M: "Most scenes are 60-120 seconds. This makes the pace steadier and easier to debug" (§II-B). "if narration is fine but code breaks, only the code will be regenerated for that scene and vice versa" (§II-C). Plan slots let "only the broken part" be fixed (Fig. 4) — [L2M](https://arxiv.org/html/2604.05266)
- EcoVid: Turn 1 writes script.md only and Turn 2 writes scene.py. After a defect report the agent must "Apply all fixing edit calls and re-invoke the verifier in one response" (App. F.3). Repairs are batched **edit calls** on the existing file, not full rewrites. EcoVid attributes its cost advantage over TEA and C2V partly to the fact that "stateless per-scene calls substantially miss KV-cache reuse and rewrite full files" (§5.1) — [EcoVid](https://arxiv.org/html/2611.40472)
- EcoVid ablation "Merged Single-Turn Script & Code" (script and code in one response) on Manim: AES 98.6→96.2, M-KC 0.829→0.794, Vis-Rel 4.64→4.48. "the model tends to shorten the narration script and omit intermediate derivation steps… the initial token savings are largely offset by additional repair turns needed to fix rougher initial code" (App. A.1, Table 7) — [EcoVid](https://arxiv.org/html/2611.40472)

### Inferences
- AniMind's Fixer edits raw code for up to 5 tries with no scope limit. The C2V evidence suggests limiting repair scope first: the failing line, then the beat block, then regenerating the section. That cut both latency (2.5–2.8×) and tokens (1.4–1.6×) compared with whole-code debug or retry. It also limits how far a weak fixer model can damage working code.
- EcoVid's two-turn split (script then code) matches AniMind's TTS-then-SpecCoder order, so that part of AniMind's design is supported by evidence.

### Gaps
- C2V does not give its line and block retry caps (K1, K2) in the HTML.
- No paper ablates per-beat incremental rendering against whole-scene rendering directly.

---

## Q3. How they bridge the gap between storyboard and rendered visuals: anchors, templates, layout grids, asset libraries

### Takeaway
Two levers have clear ablation support. First, **discrete layout scaffolds**: C2V's 6×6 anchor grid takes Element Layout from 45.2 to 82.8, and a geometry verifier takes the defect rate from 28.7% to 5.8%. Second, **external visual assets** for real-world objects: removing C2V's asset database drops TeachQuiz from 82.0 to 52.0, and TM adds an image-enhanced coding path. Rigid templates trade quality for stability. EcoVid's fixed layout template lowers AES and makes layouts across topics nearly identical (similarity >0.95). TM and LASEV still use templates as a fallback or global skeleton.

### Cited Findings
**Anchor grids (C2V)**
- Visual anchor prompt "discretizes the 2D canvas into a grid of predefined anchor points. Each grid cell is mapped to fixed Manim coordinates… This discretization transforms the placement task from a continuous positioning problem into a discrete anchoring problem… which substantially reduces the difficulty for LLMs to produce valid layouts" (§4.3(i)) — [C2V](https://arxiv.org/html/2510.01174)
- Grid granularity ablation (App. A.1.3, Table 11, GPT-4.1), EL / AT / (EL+AT)/2 / AES avg: w/o anchors 45.2 / 54.7 / 50.0 / 69.2; Center Point 49.0 / 56.4 / 52.7 / 69.7; **4×4** 76.1 / 63.0 / 69.6 / 76.9; **6×6** 82.8 / 65.6 / 74.2 / 79.0; **8×8** 77.2 / 60.6 / 68.9 / 76.0; Self-directed 48.8 / 57.3 / 53.1 / 70.3. "overly fine grids introduce clutter and element occlusion"; for Self-directed, "without explicit anchors, the model resorts to ad hoc heuristics (e.g., repeated vertical stacking)" — [C2V](https://arxiv.org/html/2510.01174)
- On TheoremExplainBench, C2V raises Element Layout from 0.59 (TEA, GPT-4o) to 0.91, and Visual Relevance from 0.79 to 0.91. Gemini 2.0 Flash shows a trade-off: "better layout and logical flow but a lower Visual Consistency (0.70 vs. 0.87)" (App. A.1.4, Table 12) — [C2V](https://arxiv.org/html/2510.01174)

**Asset libraries (C2V, TM)**
- C2V's external database: "(a) reference images aligned with the topic to anchor complex concepts and reduce hallucination, and (b) visual assets (e.g., icons, logos) that are difficult to generate from scratch… stored in a persistent cache… Caching enables reuse across sections" (§4.1). Images come from Google Images and are filtered by CLIP similarity; icons come from Iconfinder (§5.1, App. A.1.6) — [C2V](https://arxiv.org/html/2510.01174)
- Asset-selection prompt: choose "Real-world, recognizable physical objects… Visually distinctive enough that a generic shape would not be sufficient"; "NEVER include… Geometric shapes, arrows, or math-related visuals" (App. A.2.6) — [C2V](https://arxiv.org/html/2510.01174)
- Reference images also feed the storyboard prompt: "Pay attention to how information is organized spatially in the image… DO NOT reference the image directly in animations - instead recreate the concepts with Manim code" (App. A.2.5) — [C2V](https://arxiv.org/html/2510.01174)
- Limits in the authors' words: "more abstract concepts (e.g., Topology) lack clear visual counterparts… it occasionally retrieves unusable items (e.g., entirely black images that vanish against dark backgrounds), which are later removed by the Critic" (App. A.1.6) — [C2V](https://arxiv.org/html/2510.01174)
- TM's routing agent sends "content requiring photorealistic assets beyond geometric primitives" to an image-enhanced coding agent that integrates "synthesized images as programmable objects" (§2.2) — [TM](https://arxiv.org/html/2601.04204)
- TEA explains its weakest domain the same way: "Chemistry-related visualizations often rely on simple geometric primitives to illustrate complex lab equipment and molecules, which can limit their clarity" (§4.4). Chemistry has the lowest success rate (Table 1) — [TEA](https://arxiv.org/html/2502.19400)

**Templates**
- TM: "If the failure persists beyond a retry threshold τ, a fallback mechanism activates, replacing complex elements with standardized templates to improve production stability" (§2.3) — [TM](https://arxiv.org/html/2601.04204)
- LASEV: style "mainly predefined in templates"; "template-based generation with few-shot examples reduces LLM calls for 5× cost reduction" (§4.2, §5.5) — [LASEV](https://arxiv.org/html/2602.11790)
- EcoVid "Fixed Runtime Layout Template" ablation (App. A, Table 7), compared with prompt-level guidance plus geometry feedback: Manim AES 98.6→93.8, VS 0.840→0.804, and spatial occupancy similarity 0.466→0.963. Remotion AES 96.8→94.4; HyperFrames AES 96.1→91.4. "it leads to severe layout homogenization across topics… the coding agent places every explanation into the same vertical card stack… drives pairwise spatial occupancy similarity above 0.95" — [EcoVid](https://arxiv.org/html/2611.40472)

**Pre-render geometry verification (EcoVid)**
- "The verifier executes scene.py in a fast dry-run pass without pixel rendering, probes the structured scene layout G_t at 8 Hz, and reports text residuals for Mobject overlaps, occlusions, off-frame overflows, and contrast violations" (App. F.3). A defect is flagged when the pairwise overlap ratio exceeds τ_ov or any overflow ratio is above 0. Contrast and minimum font-size checks are also run (§4.2) — [EcoVid](https://arxiv.org/html/2611.40472)
- "Contiguous violations are merged into a single defect and mapped back to their enclosing sentence anchor… This yields a compact residual listing the colliding elements, offending anchors, and correction offsets without vision-token cost" (§4.2) — [EcoVid](https://arxiv.org/html/2611.40472)

### Inferences
- AniMind's QA rejections for **"wireframe shapes"** match the failure TEA describes ("simple geometric primitives to illustrate complex lab equipment") and the problem C2V and TM fix with asset retrieval or image-enhanced code. The C2V ablation puts this lever at about 30 TeachQuiz points.
- **"Misplaced arrows"** and **"missing elements"** are relational and positional errors. A discrete anchor plus occupancy table (C2V) or a bounding-box verifier (EcoVid) catches these deterministically. AniMind's spec compiler has exact geometry before rendering, so it could run the EcoVid-style check for free.
- The EcoVid template ablation warns against fixing layout by over-templating the compiler. Prompt-level layout conventions plus verification kept topic-specific layouts and scored higher AES.

### Gaps
- No paper reports how its anchor or verifier approach handles arrow endpoints or connector correctness specifically.
- EcoVid's overlap threshold τ_ov is not given numerically in the main text.

---

## Q4. How they sync narration and visuals

### Takeaway
Sync ranges from none (C2V has on-screen lecture lines but no narration audio track is described) to coarse per-scene voiceover blocks (TEA, PSA), injected waits based on speaking rate (TM, LASEV), and sentence-level symbolic anchors bound to measured TTS timestamps (EcoVid). The EcoVid ablation is the only quantified comparison: sentence anchors raise visual synchronization (VS) from 0.667 to 0.811 and synchronized duration from 52–68.5% to 96.1%.

### Cited Findings
- EcoVid mechanism: "the LLM writes the narration script in Turn 1 with a symbolic anchor attached to each sentence, and schedules every animation entrance, emphasis, and exit… using only the sentence symbol and a normalized local progress" (§4.1). "the pre-TTS syntax gate… enforces every TTS-anchor binds one sentence… rejecting drafts with missing, duplicate, or out-of-order anchors" (§4.1) — [EcoVid](https://arxiv.org/html/2611.40472)
- EcoVid Manim runtime: "Call at(self, A["s_m"]) before the animations of sentence s_m to advance the scene clock to that exact speech onset without manual self.wait() arithmetic"; script syntax is `[[s_m]]` plus optional `[[hl:name]]` highlight anchors (App. F.3) — [EcoVid](https://arxiv.org/html/2611.40472)
- EcoVid results: "removing sentence-level binding drops VS from 0.811 to 0.667 and aesthetic score from 96.8 to 89.8" (§5.2, Table 3, Remotion). "baselines stay synchronized for only 52.0%–68.5% of the video duration, and with 12.0%–19.2% frozen tails. Symbolic binding lifts synchronized duration to 96.1% and shrinks frozen tails to 1.2%" (§5.2, Fig. 5a) — [EcoVid](https://arxiv.org/html/2611.40472)
- EcoVid on the failure mode of declarative and scene-level binding: "Because scene durations and internal animation steps are allocated at coarse scene boundaries rather than bound to individual sentence timestamps, visual transitions frequently lag behind or lead ahead of the voiceover" (App. A.2). DataMagic "relies on audio-only alignment at multi-sentence scene boundaries and splits internal beats evenly… this causes intra-scene drift" (§1) — [EcoVid](https://arxiv.org/html/2611.40472)
- EcoVid Manim VS (Table 2 / Table 8, Bench60): TEA 0.573, C2V 0.575, Agent-VLM 0.746, EcoVid 0.840 — [EcoVid](https://arxiv.org/html/2611.40472)
- EcoVid "Post-Hoc Motion Filter" (reject any sentence interval with no element movement) hurts results. Manim VS 0.840→0.812, Remotion VS 0.811→0.710. "forcing extra intra-sentence movement causes the agent to insert unnecessary jitter or split coherent diagrams into fragmented steps" (App. A.1) — [EcoVid](https://arxiv.org/html/2611.40472)
- TM: "a Text-to-Speech (TTS) agent processes the script to generate the audio track while simultaneously quantifying speaking rate". The synchronization agent uses "event anchors in the debugged code and the semantic units in the script… the calculated speaking rate to determine precise trigger timestamps. It then injects temporal control logic (e.g., waiting statements) into the code" (§2.2–2.3). TTS is MiniMax (§3) — [TM](https://arxiv.org/html/2601.04204)
- LASEV: "the self.wait(T) primitive is dynamically calculated to bridge the gap between animation completion and narration end" (§3.3 footnote). Alignment rules: "(1) Step-to-time mapping: each narration segment is mapped to a visual event window. (2) Duration control: display time is determined by symbolic density" (§4.4) — [LASEV](https://arxiv.org/html/2602.11790)
- PSA uses the manim-voiceover plugin with Kokoro TTS (§3.3). Example code: `with self.voiceover(text=...) as tracker: self.play(..., run_time=tracker.duration * 0.8)`. The planner instructs "Each scene's narration should match its visual content duration (3-8 seconds of speech)" (Appendix prompts) — [PSA](https://arxiv.org/html/2601.13453)
- PSA limitation: "Static screenshots miss temporal properties like animation smoothness and audio-visual synchronization" (§6) — [PSA](https://arxiv.org/html/2601.13453)
- TEA: "The voiceover is also generated through a text-to-speech service" (§3.2); no finer sync mechanism is described in the paper — [TEA](https://arxiv.org/html/2502.19400)
- L2M: "Narration cues are linked to visual events. If they drift, either the timing will be adjusted or the whole part will be regenerated" (§II-B, Fig. 5). Pre-render checks include a "Cue/event check: timing alignment" (Fig. 7) — [L2M](https://arxiv.org/html/2604.05266)
- C2V: lecture lines are on-screen text, and the only animation allowed on them is "changing the color of corresponding line when its related animation is presented" (App. A.2.5). L2M's comparison table marks Code2Video as having no narrative voice sync (Table I). EcoVid's Table 1 marks Code2Video "Audio Sync ✗" — [C2V](https://arxiv.org/html/2510.01174); [L2M](https://arxiv.org/html/2604.05266); [EcoVid](https://arxiv.org/html/2611.40472)

### Inferences
- AniMind runs TTS per scene before the spec, so measured sentence timings exist before code is written. That is the precondition for EcoVid-style anchor binding. If the SpecCoder spec references sentence IDs instead of durations, the compiler can bind them deterministically and remove timing from what the LLM and Fixer must get right.

### Gaps
- Only EcoVid measures sync quantitatively. TM's sync gain is not ablated, and LASEV reports no sync metric.

---

## Q5. Which LLMs they used, and how strongly visual quality depends on model strength

### Takeaway
Model strength matters a great deal for whether code renders at all: TEA success ranges from 2.1% to 93.8% across backbones under the same pipeline. Within a strong pipeline, quality still scales with the backbone: C2V AES average ranges from 57.4 (Gemini-2.5 Pro) to 87.9 (Claude Opus 4.1). EcoVid argues that a deterministic harness shrinks the gap. Under EcoVid all six backbones land at 0.2–6.3% defects and AES 96.2–99.2, versus 22.3–48.2% defects for the plain VLM agent.

### Cited Findings
- C2V backbones: Claude Opus 4.1, GPT-4o, GPT-o4 mini, GPT-4.1, GPT-5 and Gemini-2.5 Pro, "with Gemini-2.5 Pro serving as Critic for refinement"; Gemini-2.5 Pro is also the aesthetics judge (§5.1) — [C2V](https://arxiv.org/html/2510.01174)
- C2V Table 1 (AES avg / TeachQuiz). Direct code LLM: GPT-5 32.7/36.5; GPT-4.1 34.2/37.0; Claude Opus 4.1 37.8/40.0. C2V agent: Gemini-2.5 Pro 57.4/72.0; GPT-4o 60.0/44.0; GPT-o4 mini 67.8/48.5; GPT-5 72.2/80.0; GPT-4.1 79.0/82.0; Claude Opus 4.1 87.9/86.0. Human 3B1B: 99.7/97.1. EL for C2V ranges from 70.3 (Gemini/GPT-4o) to 90.6 (Claude Opus 4.1) — [C2V](https://arxiv.org/html/2510.01174)
- TEA (same model for planner and coder). Success rates (Table 1): o3-mini 93.8%; GPT-4o 55.0%; Gemini 2.0 Flash 14.6%; Claude 3.5 Sonnet v1 2.1%. With RAG: o3-mini 82.1%; GPT-4o 45.8%; Gemini 20.4%; Claude 14.6%. Quality on successful videos (Table 2) is flat: overall 0.76–0.79, and Element Layout 0.57–0.65 for every model, against 0.73 for human-made — [TEA](https://arxiv.org/html/2502.19400)
- TEA human preference (App. C, Table 6) runs opposite to success rate. Gemini 2.0 Flash videos were top-ranked for clarity 70.6% and visual appeal 61.8% of the time; o3-mini 20.6%/23.5%; GPT-4o 8.8%/14.7% — [TEA](https://arxiv.org/html/2502.19400)
- TM: "switchable dual-engine configuration: it either invokes Gemini-3… or leverages a locally deployed Qwen3-32B… optimized for high-fidelity Manim code generation". Qwen3-32B was fine-tuned with LoRA (r=128, α=256) on "3735 high-quality human-annotated pairs" with curriculum learning (§3) — [TM](https://arxiv.org/html/2601.04204)
- TM Table 1 (GPT-5.2 judge, 1–10). Gemini variant: Spat. 7.97, overall 7.91. Qwen-32B variant: Spat. 7.42, overall 7.59. Human: Spat. 8.22, overall 8.29. Sora 2: 7.36 / 7.57 — [TM](https://arxiv.org/html/2601.04204)
- LASEV: "We use DeepSeek-R1 as the backbone LLM with a maximum of 3 refinement iterations per stage" (§5.1) — [LASEV](https://arxiv.org/html/2602.11790)
- PSA: "planner and coding agents powered by GPT-5 mini" (§1). The VLM used for screenshot analysis is not named in the body — [PSA](https://arxiv.org/html/2601.13453)
- EcoVid: all methods use "Qwen3.8-Max-Medium" for the main comparison (Table 2). Backbone sweep (Table 6), Agent-VLM → EcoVid, defect rate / AES: GLM-5.3 30.4%→6.1% / 87.6→96.8; DeepSeek-V4.1 26.8%→5.2% / 89.9→97.1; Kimi-K3.1-Pro 48.2%→0.9% / 81.9→98.9; Gemini-4-Argon 28.7%→5.2% / 89.4→97.1; GPT-5.6 28.9%→6.3% / 87.1→96.2; Claude-Opus-5.5 22.3%→0.2% / 88.2→99.2 — [EcoVid](https://arxiv.org/html/2611.40472)
- EcoVid conclusion: "offloading mechanical bookkeeping to our harness is more efficient and effective than scaling interaction frequency or substituting frontier models" (§6) — [EcoVid](https://arxiv.org/html/2611.40472)
- L2M does not name its LLM; it states only "low-temperature decoding for code generation" (§II-D) — [L2M](https://arxiv.org/html/2604.05266)

### Inferences
- AniMind uses gpt-oss-20b, a small model, as the Fixer that edits raw Manim code. In TEA, weaker coders failed to render most of the time even with 5 retries, so a small fixer making free-form edits is a plausible cause of the "Fixer breaks syntax" symptom. The evidence favors either a stronger model for repair or narrowing the repair surface (scoped edits, spec-level edits, or the deterministic checks of EcoVid and TM).
- The PSA, TEA and EcoVid evidence together says that VLM perception quality caps how useful a VLM QA loop can be (see Q8). Swapping in a stronger vision model is less clearly supported than moving geometry checks out of the VLM.

### Gaps
- No paper tests open-weight gpt-oss models or a 20B-class model as a fixer.
- TEA's preference study used only 3 topics and 18 annotators.

---

## Q6. Which ablations show the biggest quality levers, with numbers

### Takeaway
Ranked by effect size: (1) planning or storyboard stage: C2V w/o Planner −40.9 AES / −41.5 TeachQuiz; (2) LLM critique and quality gates: LASEV semantic critique +40 points Publishable; (3) geometry or anchor scaffolds: C2V anchors +9.8 AES / +26.8 quiz, EcoVid geometry feedback 28.7%→5.8% defects; (4) external assets: C2V −10.9 AES / −30.0 quiz without them; (5) sentence-level timing: EcoVid VS +0.144; (6) retry budget: TEA 0–7% → 91–96% success from N=0 to N=5. VLM critique on its own adds the least: C2V w/o Critic −6.5 AES, PSA's one-shot VLM loop changes layout 3.64→3.66.

### Cited Findings
- C2V components (Table 4/7, GPT-4.1; full system 79.0 AES / 82.0 quiz): w/o Planner 38.1 (−40.9) / 40.5 (−41.5); w/o External Database 68.1 (−10.9) / 52.0 (−30.0); w/o Visual Anchor 69.2 (−9.8) / 55.2 (−26.8); w/o Critic 72.5 (−6.5) / 60.7 (a 21.3-point drop, computed from the table). "TeachQuiz is more sensitive than Aesthetics"; "each modest alone, but jointly essential" (§5.3) — [C2V](https://arxiv.org/html/2510.01174)
- C2V headline [also in abstract]: "direct code-centric generation improves TeachQuiz by 30%. Our full Planner–Coder–Critic pipeline further delivers a stable 40% gain" (§1). "visual anchor points drive improvements in element layout, while the Planner enhances LF and AD. However, limitations remain in AT and VC" (§5.2) — [C2V](https://arxiv.org/html/2510.01174)
- LASEV (Table 2), Chinese / Math, Usable–Publishable–Perfect. Single-agent only 64.0/42.0/0.0 and 60.0/50.0/30.0; w/o Semantic Critique 74.0/52.0/0.0 and 77.6/77.6/48.0; w/o Few-shot 90.0/86.0/6.0 and 84.0/84.0/30.0; w/o Tool-based Critique 86.0/69.8/2.3 and 78.0/60.0/16.0; w/o Rule-based Critique 84.0/82.0/10.0 and 88.0/80.0/16.0; Full 96.0/92.0/4.0 and 96.0/96.0/58.0. "Semantic Critique provides the largest gain (40.0 points on Chinese Publishable Rate…)… Tool-based Critique contributes 22.2 points… Rule-based Critique adds 10.0 points" (§5.3) — [LASEV](https://arxiv.org/html/2602.11790)
- LASEV caveat in the authors' words: on Chinese, strict rule compliance "occasionally introduce[s] minor rephrasing artifacts scored as 2 rather than 3", so Perfect Rate falls 10.0→4.0 while Publishable rises 82.0→92.0 (§5.3) — [LASEV](https://arxiv.org/html/2602.11790)
- EcoVid component ablation (Remotion, Table 3): w/o Geometry-Aware Feedback gives Def. 28.7% (vs 5.8%), AES 88.4 (vs 96.8), M-KC 0.668 (vs 0.820), 29.7 calls (vs 13.3), 806K tokens (vs 243K). w/o Symbolic Timing Binding gives Def. 9.1%, VS 0.667, AES 89.8 — [EcoVid](https://arxiv.org/html/2611.40472)
- EcoVid feedback-frequency sensitivity (Table 4), frames / recall / transient recall / Def.: VLM Stills 6.1 / 34.2% / 11.5% / 28.7%; 1 Hz geometry 60 / 61.1% / 23.0% / 7.4%; 8 Hz (used) 478 / 94.1% / 86.0% / 5.8% in 2.1 s; 15 Hz 896 / 100% / 100% / 5.6% — [EcoVid](https://arxiv.org/html/2611.40472)
- EcoVid bounded post-render review: "allowing at most one post-render review pass on a nine-frame contact sheet helps the model address global visual balance or color grouping issues that bounding-box checks alone do not capture. Removing this single-pass limit leads the agent to spend extra turns making minor cosmetic adjustments… without further reducing layout defects or improving pedagogical quality" (App. A.1) — [EcoVid](https://arxiv.org/html/2611.40472)
- TEA retry ablation (Table 3, o3-mini, baseline/RAG cumulative success). Easy: N=0 7%/5%, N=1 51%/33%, N=2 73%/66%, N=3 86%/71%, N=5 93%/73%. Hard: N=0 3%/3%, N=2 81%/51%, N=5 96%/73%. "at N=0, the success rate is extremely low while N=5 achieves up to 90% success rate" (§3.2) — [TEA](https://arxiv.org/html/2502.19400)
- TEA on RAG: it "yielded mixed results… Many retrieved references were overly generic or lacked relevance, leading to incorrect function calls" (§4), and "significantly increased token usage and inference time" (§6) — [TEA](https://arxiv.org/html/2502.19400)
- PSA, V1 → V2 after the one-shot VLM screenshot refinement: "Layout Quality (3.64→3.66), Scene-Content Alignment (3.31→3.53), and Max Scene Visual Quality (3.98→4.05)" (§5.2) — [PSA](https://arxiv.org/html/2601.13453)
- C2V TeachQuiz evidence-source ablation (App. A.1.1, Table 9; Unlearn 5.0 → Relearn 85.0–91.0). Text-only TQ 22.1–27.2; Animation-only 72.1–76.6; Random video 2.0–5.0. "text and animation are complementary" — [C2V](https://arxiv.org/html/2510.01174)

### Inferences
- For AniMind, the strongest levers by this evidence are, in order: (a) keep the strong storyboard stage, which AniMind already has; (b) add deterministic geometry and anchor checks before rendering; (c) add an asset path for real-world objects; (d) bind narration timing at sentence level. A pixel-VLM QA loop is the weakest measured lever, and C2V and EcoVid both use it only for refinement after a structured layout pass.
- LASEV's biggest gain came from an LLM *semantic* critic gating each artifact with rubrics and few-shot examples before assembly. That is closer to AniMind's Producer review than to its vision QA.

### Gaps
- No paper ablates a declarative-spec compiler against raw codegen on visual quality. LASEV's template assembly is the closest case and is not separately ablated.

---

## Q7. Remaining failure modes, in the authors' own words

### Takeaway
Across all systems, the residual problem is fine-grained layout: overlap, misalignment, inconsistent sizing, clipped elements. It is followed by Manim API hallucination and LaTeX errors, and then by verbosity or redundancy. Several authors say VLM critics are themselves a failure source: they miss frame-level occlusions and cannot give coordinates.

### Cited Findings
- TEA: "Generated animations frequently exhibited minor visual layout inaccuracies, such as misaligned text elements, overlapping shapes, and inconsistent object sizes… This happens particularly in the medium and hard difficulty levels" (§1). "most of the generated videos exhibit minor element layout issues, such as overlapping texts, inconsistent sizes, or suboptimal object positioning" (§4.4) — [TEA](https://arxiv.org/html/2502.19400)
- TEA error analysis: "The most common issue was Manim code hallucinations… nonexistent functions, modules, object properties, or image assets, as well as incorrect function signatures… The second major issue stemmed from LaTeX rendering errors… Lastly, general coding errors… missing imports, undefined variables" (§4.3). "Despite the implementation of a retry mechanism with up to five attempts, code reliability remain critical challenges" (§6) — [TEA](https://arxiv.org/html/2502.19400)
- C2V: "models can identify issues (e.g., 'the cat icon is misplaced') but struggle to provide actionable corrections. They often fail to indicate the direction or distance needed to adjust the element" (§4.3). Human study: "Participants give lower layout scores (EL) to videos from Code2Video, as humans are highly sensitive to even brief occlusions, whereas VideoLLMs often miss such frame-level issues" (§5.3). "professional videos still lead in storytelling, nuanced sequencing, and explanatory depth" (§5.2) — [C2V](https://arxiv.org/html/2510.01174)
- EcoVid: "pixel-level VLM critique mislocalizes spatial collisions and misses transient motion. Vision models cannot locate precise bounding-box coordinates on dense canvases, so their proposed shifts fail to resolve overlaps. Meanwhile, sparse screenshot inspection misses most static and transient mid-animation collisions" (§1). In iterative VLM-guided workflows "the VLM judge cannot reliably estimate the required coordinate adjustments from rendered images alone, leaving high rest-frame defect rates despite substantial token usage" (App. A.2) — [EcoVid](https://arxiv.org/html/2611.40472)
- EcoVid on cost: "Tracing native VLM agent trajectories reveals that 75.4% of model calls and 75.0% of tokens are consumed by mechanical bookkeeping, such as feeding screenshots into a vision model to hunt for layout bugs, probing frames, and parsing speech timestamps" (§1) — [EcoVid](https://arxiv.org/html/2611.40472)
- PSA [abstract-only for the following sentence]: "human interpretation and qualitative analysis reveal several minor and major issues, both in the visual layout of elements and in how the AI evaluates and interprets images during feedback… key limitations in the agent's ability to write reliable Manim code." Body: "the most prevalent issue is redundancy and verbosity (appearing 36 times), followed by visuals/graphics issues (18), and LaTeX formatting problems. Theorem questions had higher frequency of visual issues" (§5.3) — [PSA](https://arxiv.org/html/2601.13453)
- LASEV, Math error distribution (Table 4): presentation flaws 22.0%, minor redundancy 6.0%, imprecise description 4.0%, minor step skipping 2.0%, non-optimal method 2.0%, auxiliary line issues 2.0%; critical issues: solution error 2.0%, misreading 2.0%. Total non-perfect 42.0%. Production failures (Table 5, >20M videos): policy filtering 1.30%, solution/script generation failure 1.32%, "Animation/LaTeX compilation failure 0.90%", infrastructure 0.06%. "residual failures arise mainly from bounded local generation and tool-execution issues, rather than from unstable iterative drift" (§5.4) — [LASEV](https://arxiv.org/html/2602.11790)
- L2M: Fig. 2 "shows a common problem, including label overlaps or spacing issues, which is further adjusted with HITL" (§II). "LLMs often drift in notation and style. Code can also break after library updates" (§II-D). Students reported "occasional overload when multiple visual elements moved simultaneously" (§IV-G) — [L2M](https://arxiv.org/html/2604.05266)
- C2V asset retrieval "occasionally retrieves unusable items (e.g., entirely black images that vanish against dark backgrounds)" (App. A.1.6) — [C2V](https://arxiv.org/html/2510.01174)

### Inferences
- AniMind's symptom chain (VLM QA rejects for misplaced arrows or missing elements, then the Fixer edits and breaks syntax) combines two failure modes the papers name separately: VLM critics give non-actionable spatial feedback (C2V, EcoVid), and LLM code edits hallucinate or break the API (TEA). Feeding vague VLM complaints into free-form code edits by a small model stacks both risks.

### Gaps
- No paper reports how often its VLM critic's fix *introduced* a new render error. AniMind's specific failure (the fixer breaking syntax after QA) is not measured anywhere.

---

## Q8. What success or pass rates they report, and how they measure them

### Takeaway
"Success" means very different things: render completion (TEA 93.8%, PSA 100% [abstract-only]), expert-rubric Publishable rate (LASEV 92–96%), no manual intervention needed (TM 75.2% of pages), production pass rate (LASEV 96.42%), or VLM-judge scores (C2V, TM, EcoVid, PSA). Only C2V's TeachQuiz, L2M's learner A/B study and LASEV's expert panel go beyond a VLM or LLM judge. Several metrics are designed or judged by the same family of models the systems use.

### Cited Findings
- TEA: success = "all constituent scenes are successfully rendered" within N=5 retries; o3-mini 93.8% [also in abstract]. Quality metrics use GPT-4o (text, from SRT transcripts, and keyframes) and Gemini 2.0 Flash (video chunks), combined by geometric mean at temperature 0 (§3.3). Agreement with humans (Table 4, Spearman): Visual Relevance 0.72, Element Layout 0.42, Accuracy & Depth 0.14, Logical Flow 0.16, Visual Consistency 0.17 — [TEA](https://arxiv.org/html/2502.19400)
- PSA [abstract-only]: "Using GPT-5-mini, our agent achieved a 100% video-completion rate and an average automated score of 3.8/5" on 32 videos. Body: LLM-as-judge score 0–5 = "Solution Quality (5%), Explanation Quality (10%), Visual Quality (60%), and Error Penalty (25%)"; mean Overall Score Easy 3.90, Medium 3.79, Hard 3.72, Theorem 3.82; Visual Quality Score 3.23–3.42 (Table 1). Hard problems averaged about 19 minutes (§5.4) — [PSA](https://arxiv.org/html/2601.13453)
- C2V: VLM-as-judge (Gemini-2.5 Pro) on five 100-point axes: EL, AT, LF, VC, AD. TeachQuiz is defined as "a novel end-to-end metric that quantifies how well a VLM, after unlearning, can recover knowledge by watching the generated videos" [abstract and §3.3]. Unlearning is prompt-based on Gemini-2.5 Pro: "contextual masking", "uncertainty injection" ("INSUFFICIENT EVIDENCE") and "progressive forgetting validation", with 10 four-option MCQs per topic that "emphasize visually grounded reasoning" (App. A.1.1). Human study: 5 groups × (6 middle-school + 2 undergraduate) participants, 20 topics, 5 quiz questions each (§5.3); middle-school TeachQuiz for C2V Claude 88.1 vs undergraduate 55.0 (Table 10) — [C2V](https://arxiv.org/html/2510.01174)
- LASEV: three experts per video on a 0–3 rubric; "Publishable Rate (the percentage of videos with score ≥2, serving as the primary metric for real-world deployment)"; "all three experts assign identical scores to 85% of the evaluated videos"; 493 Chinese and 510 Math problems (§5.1). Production: "over 20 million generated videos… overall failure-or-filtering rate is 3.58%" (§5.4). Cost: "$0.07 per 2-minute video"; throughput "1M videos per day" (Table 3) — [LASEV](https://arxiv.org/html/2602.11790)
- TM: GPT-5.2 scores all metrics on 1–10; "agreement rate between the experts and GPT-5.2 reached 81.71%" over 300 sampled videos (§3). Deployment: "over 75.2% of pages require no manual intervention, while the remainder are finalized within an average of just 1.88 interaction rounds"; ">1000 educators", ">30,000 minutes" generated; "a standard 45-hour semester-long course is approximately $83.70, a mere 0.3% of traditional" cost; production ratio 2.46 (Gemini) / 3.47 (Qwen) minutes of production per minute of video, vs 12.80 for Sora 2 and 24.46 for human (§3.1–3.2, Table 1) — [TM](https://arxiv.org/html/2601.04204)
- EcoVid metrics (App. F.4): Def. = share of stationary rest frames with overlap, occlusion or overflow "via an independent 15 Hz full-AST layout probe"; VS = VLM judge picks the matching sentence for each silent, narration-masked segment, with the neighbouring sentences as hard distractors; AES = 100·(0.55·P_geo + 0.45·S_act)·(1−0.4·Def.); M-KC = (KC·(1−Def.)·S_sync)^(1/3). Manim headline (Table 2): Def. 2.8% vs TEA 9.1% / C2V 13.3% / Agent-VLM 15.4%; cost $0.21 vs $0.41 / $0.39 / $0.49; 12.8 calls. Abstract: "cuts token usage by 84% and API cost by 57%, reduces layout defects to 2.8%" — [EcoVid](https://arxiv.org/html/2611.40472)
- L2M: within-subject A/B study, N=100 undergraduates, LLM animations vs PowerPoint. Body Table III: post-test 74.42 vs 69.05; learning gain 13.91 vs 9.58 (d=0.67); engagement d=0.94; workload d=0.41; satisfaction d=1.64; ANCOVA F(1,197)=38.85. **Conflict:** the abstract states "post-test scores (83% vs. 78%, p < .001)" [abstract-only], which does not match Table III. Also, §IV-F says lower-prior learners showed "a larger benefit… (M=2.31) compared to their High prior-knowledge peers (M=5.15)", while Fig. 11 and §V-B say higher-prior learners gained more. The numbers support the latter. L2M reports no generation success rate — [L2M](https://arxiv.org/html/2604.05266)

### Inferences
- If AniMind uses a vision-LLM QA as its pass/fail gate, it inherits the weakest-validated measurement in this literature. TEA's Element Layout metric correlates with humans at only ρ=0.42. EcoVid's VLM-stills baseline recalls 34.2% of defects. C2V reports VideoLLMs "often miss" brief occlusions that humans penalize. A deterministic geometry gate, with the VLM kept for one bounded aesthetic pass, is the configuration with the best measured outcomes (EcoVid).
- EcoVid's AES and M-KC include (1−Def.) terms, and EcoVid's verifier optimizes Def. directly. Part of its AES margin is therefore built into the metric, so the independent 15 Hz Def. measurement is its most trustworthy number.

### Gaps
- No common benchmark covers all seven systems. EcoVid is the only paper that runs TEA and C2V side by side under one model (Qwen3.8-Max-Medium), and its baselines may not be tuned as the original authors would.
- TM and LASEV give no per-component ablation of their layout or sync agents.
