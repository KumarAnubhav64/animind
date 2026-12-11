# Newest (late-2026) work on LLM code-rendered educational animation, how it is evaluated, and which models work

Scope note: researched 2026-12-10. Every paper below was opened on its arxiv.org abstract or HTML page (or appeared in an arxiv.org search listing, as marked). "[abstract-only]" means numbers come only from the abstract page. "[full text]" means numbers come from the arXiv HTML full text, read through an automated extractor, so check the cited table before quoting in a final report. Papers on the "already known" list are left out except where a newer version or model/eval evidence directly answers a question here (marked "known paper, used only for X").

An arXiv search for "Manim" sorted by date (fetched 2026-12-10) returned only these 2026 Oct–Dec items: EcoVid 2611.40472 (30 Nov), CodeReel 2611.22967 (17 Nov), ManimCode 2611.08294 (5 Nov), See Before You Code v-update (28 Nov), ManimAgent v3 (22 Oct), SGA v-update (9 Sep). No 2612.xxxxx Manim paper was listed — [arXiv search "Manim"](https://arxiv.org/search/?query=Manim&searchtype=all&abstracts=show&order=-announced_date_first&size=50)

## Q1. New papers (not on the known list) on code-rendered educational animation, layout, or visual verification

### Takeaway
The known list misses about six relevant 2026 papers. The most important for AniMind are ManimAgent (memory of past failures instead of fine-tuning; EMNLP 2026; v3 Oct 2026), ALGOGEN (an LLM writes a declarative trace and a deterministic renderer compiles it to Manim, which is close to AniMind's spec→compiler design), CodeReel (render-time acceleration for code-to-video agents, Nov 2026), and two code-to-video agent benchmarks, VibeVideoBench (Oct–Dec 2026) and FrontierVideo (Nov 2026). SimuScene (2602.10840) is the only 2026 paper found that benchmarks gpt-oss-120b/20b on code-rendered animation.

### Cited Findings

**ManimAgent: Self-Evolving Multimodal Agents for Visual Education — arXiv 2606.30296 (v1 29 Jun 2026; v3 22 Oct 2026; "Accepted to EMNLP 2026 (Main Conference)")** — [abs](https://arxiv.org/abs/2606.30296), [HTML v3](https://arxiv.org/html/2606.30296v3)
- Method [abstract]: no weight updates. A "dual-channel Episodic Memory Bank" (EMB) is built from the agent's own task stream. After an animation converges, a VLM scores rendered keyframes. Successes are stored as soft reference examples and validated failure patterns as hard "known pitfalls". The task is paper section → Manim animation — [abs](https://arxiv.org/abs/2606.30296)
- Models [full text]: one "GPT-5.5-family endpoint" serves all text agents and the VLM reviewer. The weak-VLM ablation swaps in Step-3.7-Flash. Retrieval uses all-MiniLM-L6-v2 + Faiss IndexFlatIP — [HTML](https://arxiv.org/html/2606.30296v3)
- Splits [full text]: 39 memory-building tasks, 33 fixed-probe tasks, 40 cross-test tasks, a 25-task human-scoring subset, and a 195-paper holdout — [HTML](https://arxiv.org/html/2606.30296v3)
- Main results, Table 1 [full text] (Pass@1 = human-judged first-attempt usable; reflection rounds = text retries + visual revisions; human quality = mean of five 1–5 dims): VLM reflection only 68.5 / 12.2 / 3.41; Manim-code RAG 83.3 / 11.4 / 3.65; Random EMB 69.6 / 11.3 / 3.42; EMB@0 62.0 / 12.2 / 3.26; EMB@100 75.0 / 10.8 / 3.43; EMB@200 (full) 84.9 / 6.5 / 3.88 — [HTML](https://arxiv.org/html/2606.30296v3)
- Ablations [full text]: no failure memory (ℳ⁻) 80.9 / 11.6 / 3.52; no success memory (ℳ⁺) 70.0 / 12.0 / 3.40; weak VLM 80.0 / 8.6 / 3.42 — [HTML](https://arxiv.org/html/2606.30296v3)
- Failure-memory fields [full text]: trigger, root cause, fix recipe, code fragments, diagnostic. Render-error classes: python, latex, manim_runtime, timeout, unknown. Visual-review axes: logical flow, layout/occlusion, accuracy — [HTML](https://arxiv.org/html/2606.30296v3)
- Cost [full text]: about 36–38K LLM tokens and 20–23K VLM tokens per task, 19–31 minutes per task — [HTML](https://arxiv.org/html/2606.30296v3)
- Code [full text]: https://github.com/jwj1342/Paper2Manim; project page https://manimagent.github.io/ (repo contents not checked) — [HTML](https://arxiv.org/html/2606.30296v3)
- Caveat: full EMB (84.9) is barely above plain Manim-code RAG (83.3) on Pass@1. The clear gain is in reflection rounds (6.5 vs 11.4) — [HTML](https://arxiv.org/html/2606.30296v3)

**ALGOGEN: Tool-Generated Verifiable Traces for Reliable Algorithm Visualization — arXiv 2605.12159 (v1 12 May 2026, cs.AI/cs.GR)** — [abs](https://arxiv.org/abs/2605.12159), [HTML](https://arxiv.org/html/2605.12159)
- Method [abstract]: separates algorithm execution from rendering. The LLM writes a Python tracker that emits "VTA-JSON" traces (Visualization Trace Algebra, "a monoid over algorithm visual states and operations"). A Rendering Style Language (RSL) templatizes layouts, and a deterministic renderer compiles trace + RSL to Manim, LaTeX/TikZ or Three.js. The authors attribute end-to-end failures to "element overlap" and inter-frame inconsistency — [abs](https://arxiv.org/abs/2605.12159)
- Headline [abstract]: LeetCode AV benchmark with 200 tasks; "17.3%" average success-rate improvement, 99.8% vs 82.5% — [abs](https://arxiv.org/abs/2605.12159)
- Models [full text]: run via SiliconFlow API. DeepSeek-V3.1 200/200, Qwen3-235B 199/200, GLM-4.6 200/200 trace success. Without repair, pass@1 averages 91.0% (Qwen3 89.5%), rising to 99.5% after up to 3 error-guided repair rounds. Baseline Manim-Direct scores 82.5% without RAG and 79.0% with RAG (RAG hurt) — [HTML](https://arxiv.org/html/2605.12159)
- AES total (Code2Video aesthetic scorer) [full text]: VTA+RSL 90.17; VTA-only 88.45; manim_direct 87.52; Code2Video 74.90. The AES evaluation sets differ in size (200/599/156/127/200 videos), so these are not like-for-like — [HTML](https://arxiv.org/html/2605.12159)
- No human evaluation. Code is "planned" for release under MIT; project page https://algenlab.github.io/algogen/ — [HTML](https://arxiv.org/html/2605.12159)
- Caveat [full text]: the 99.8% trace success is not directly comparable to the baselines' full-render success — [HTML](https://arxiv.org/html/2605.12159)

**CodeReel: Accelerating Code-to-Video Agents with Exact Frame Reuse and Blocking-Aware Scheduling — arXiv 2611.22967 (v1 17 Nov 2026; Shen & Lu, NUS)** — [HTML](https://arxiv.org/html/2611.22967)
- Method [full text]: each frame is keyed by the drawing commands it issues, so identical frames are reused even when time-shifted. Verdict checks (text overlap, reading time, subtitle timing, blank/dark frames, resolution, determinism) run first and in parallel, and renders start speculatively during agent "think time" — [HTML](https://arxiv.org/html/2611.22967)
- Numbers [full text]: agent wait is cut "36.3%" vs Rebuild and "57.9%" vs Sequential on 32 cores (wait ratio 0.64×, 95% CI 0.61–0.66). On 8 cores the ratio is 0.67× and on 4 cores 0.75×. On time-shifting edits CodeReel renders 43.9% of frames vs "Manim-style caching renders 99.8%". Similarity-based reuse left about 7.0% stale frames vs 0 for CodeReel — [HTML](https://arxiv.org/html/2611.22967)
- Evaluated with Claude Opus/Sonnet/Haiku 5.5, DeepSeek V4 and GPT-6.1. Uses six Code2Video topics. No gpt-oss or Qwen — [HTML](https://arxiv.org/html/2611.22967)

**VibeVideoBench: Evaluating Multimodal Agents on Code-Driven Video Generation — arXiv 2610.35864 (v3 dated 01 Dec 2026; BUPT et al.)** — [HTML](https://arxiv.org/html/2610.35864)
- 239 tasks in 12 categories (209 EN / 30 ZH); 12,985 L2 rubric checks (~54 per task); 1,449 L1 checks; 1,195 L3 rubrics; 2,151 scored rollouts over 9 systems — [HTML](https://arxiv.org/html/2610.35864)
- Headline: "the highest L2 strict success rate is only 76.3%" (Claude Opus 5.5). Manim was used in only 8 runs across all systems; agents mostly built custom cairo/PIL/canvas pipelines — [HTML](https://arxiv.org/html/2610.35864)
- Of 224 runs with no playable video, 169 were final renders that started too late, ran too slowly, or never started (render time is a real failure mode) — [HTML](https://arxiv.org/html/2610.35864)

**FrontierVideo: Benchmarking Coding Agents for Professional Video Production — arXiv 2611.39988 (v1 29 Nov 2026)** — [HTML](https://arxiv.org/html/2611.39988v1)
- 100 tasks in 5 categories (80 Reconstruction, 20 Creation); 6 h per task. Reconstruction is scored by executing the submitted and reference projects and comparing object properties, with linear partial credit (e.g., "a 12 px offset with a 24 px zero point earns 50") — [HTML](https://arxiv.org/html/2611.39988v1)
- Overall: Claude Opus 5.5 60.9; GPT-6.1 Sol 51.4; GLM 5.3 38.7; DeepSeek V4.1 Flash 29.8; MiMo V2.6 Pro 29.0; Kimi K3 27.8; Step 5 Preview 26.8 — [HTML](https://arxiv.org/html/2611.39988v1)
- Finding: a framing-error control showed the total score can hide layout errors. "doubling the tangent of the half field of view dropped the total only from 100 to 95.46, while the framing subset fell to 21.94" — [HTML](https://arxiv.org/html/2611.39988v1)
- Code: https://github.com/FrontierVideo/FrontierVideo; data on HF `FrontierVideo/frontiervideo-media-public` — [HTML](https://arxiv.org/html/2611.39988v1)

**SimuScene: Training and Benchmarking Code Generation for Physics-Inspired Animations — arXiv 2602.10840 (v2 dated 13 Aug 2026; MBZUAI/SYSU)** — [HTML v2](https://arxiv.org/html/2602.10840v2)
- 52 physics concepts in 5 domains; 7,659 scenarios (7,325 train / 334 human-verified test); each test scenario has ≥4 VLM verification questions. Accuracy = share of outputs that pass all VLM questions — [HTML](https://arxiv.org/html/2602.10840v2)
- Manim is not named in the extracted text. The task is LLM-written Python rendered to MP4, so it is adjacent to AniMind, not identical — [HTML](https://arxiv.org/html/2602.10840v2)
- RL on Qwen3-32B: Avg@8 11.1 → 36.9; Pass@8 30.5 → 72.2 — [HTML](https://arxiv.org/html/2602.10840v2)

**Smaller or adjacent 2026 items (verified on arXiv)**
- ANVIL: Analogies and Videos for Lecturers — 2605.16295 (15 Apr 2026): concept definitions → analogies → screenplays → Manim, for CS teaching [listing summary only] — [arXiv search listing](https://arxiv.org/search/?query=Manim&searchtype=all&abstracts=show&order=-announced_date_first&size=50)
- Imperfect Visual Verification for Code Edition: A Case Study on TikZ — 2606.15693 (abs page says v1 submitted 9 Apr 2026, which conflicts with the 2606 ID; verify). [abstract-only] Imperfect visual verifiers reach "an F1-score of up to 0.815" at judging whether a visual instruction was applied. Feedback added "11 to 20 additional perfect customizations" for Qwen3-VL-30B-A3B-Instruct, and Gemini-3 gained about +5. Feedback works only when it "precisely identifies image issues", is actionable, covers all problems and stays grounded in the instruction — [abs](https://arxiv.org/abs/2606.15693)
- Exploring Agentic Workflows for Generating High Quality Math Visual Aids — 2607.09839 (10 Jul 2026). [abstract-only] An LLM writes QA questions from quality criteria and a VLM answers them on the rendered diagram to drive revision. Exploratory; finds "spatial reasoning needs to improve" and generated QA questions don't yet cover diagram features comprehensively. No numbers in the abstract — [abs](https://arxiv.org/abs/2607.09839)
- VisualTalk-Bench — 2611.25444 (19 Nov 2026): avatar-led explainer videos; 800 reference videos, 100 eval requests, 5 dims (incl. Speech-Visual Consistency, Avatar-Content Pointing); 26-participant user study. [abstract-only; no numbers] — [abs](https://arxiv.org/abs/2611.25444)
- AnimWeb-Bench — 2611.09769 (6 Nov 2026): 124 animated webpages; 14 MLLMs + 3 coding agents. [abstract-only] "Explicit frame inspection and render feedback improve the reconstruction quality of coding agents" — [abs](https://arxiv.org/abs/2611.09769)

### Inferences
- ALGOGEN and AniMind independently converge on "LLM emits a declarative intermediate representation; a deterministic compiler owns layout." ALGOGEN is the closest published precedent to cite for AniMind's spec→compiler design. Its layout templating (RSL) plus deterministic rendering is the part that removed overlap failures.
- ManimAgent shows a no-fine-tuning way to improve over time: store validated failure "pitfalls" with fix recipes and retrieve them in later runs. It fits a GPU-less, free-tier setup better than ManimCode/ManimTrainer-style training. Its main measurable win is fewer repair rounds (12.2 → 6.5), which matters under Groq rate limits.
- CodeReel and VibeVideoBench both show that render latency, not just code correctness, decides whether agent loops finish. AniMind should log render time per repair round.

### Gaps
- No 2612.xxxxx (December 2026) paper on Manim or educational code-rendered animation was found in arXiv search on 2026-12-10.
- I did not open the ManimAgent or ALGOGEN GitHub/project pages to confirm that code is actually public.
- ANVIL (2605.16295) was seen only in the arXiv listing, not opened.

## Q2. Metrics and benchmarks used in 2026 for visual correctness and layout quality, and how they are computed

### Takeaway
2026 papers measure visual and layout correctness in four ways. Render/executability rates are cheap and objective but shallow. Rule- or geometry-based layout checks (overlap, overflow, object-property tolerances) are objective and best for layout. Rubric or question-based VLM checks with binary verdicts are the most common way to check semantic correctness. Reference-similarity scores (SSIM/CLIP/DTW, AES aesthetic model) are used, but papers themselves flag their weaknesses. The strongest benchmarks combine programmatic checks with binary rubric items and keep human ratings as the final arbiter.

### Cited Findings
- VibeVideoBench, three levels: L1 = programmatic delivery checks (ffprobe, decode, audio levels, VAD, Whisper language ID). L2 = task-specific rubric checks returning pass/fail/unknown/n/a "with timestamped evidence", where L2 pass = #pass/(#pass+#fail) and L2 strict = no core check fails and ≥1 passes. L3 = five 1–5 dims (visual quality, aesthetics, content logic, timing and motion, audio), averaged. Human Elo comes from a Bradley–Terry fit on blind pairwise votes — [VibeVideoBench HTML](https://arxiv.org/html/2610.35864)
- FrontierVideo: object-level property checks (position, size, color, timing, motion) per criterion, with 0–100 credit and linear falloff between full- and zero-credit bounds. Frame-level metrics are used only as unscored diagnostics. The Creation track uses VLM binary pass/fail on screenplay-derived criteria — [FrontierVideo HTML](https://arxiv.org/html/2611.39988v1)
- ManiBench (known paper; metric definitions only): Executability = run completes with no exceptions, deprecated imports or deprecation warnings (60 s sandbox timeout). VCER = version-conflict errors via 40+ regex patterns. Alignment and Coverage are keyword-based heuristics, which the paper calls "conservative lower-bound estimates". "no human evaluation has been conducted" — [ManiBench HTML](https://arxiv.org/html/2603.13251)
- ManimTrainer (known paper; metric definitions only): Render Success Rate, plus Visual Similarity computed from SSIM and CLIP-embedding similarity with DTW alignment against reference videos. No VLM critic and no human agreement — [2604.18364 HTML](https://arxiv.org/html/2604.18364)
- SimuScene: Executable Rate, Render Rate, Playable Rate, and Accuracy = share of outputs passing all (≥4) VLM verification questions per scenario. Reported as Avg@8 and Pass@8 — [SimuScene HTML](https://arxiv.org/html/2602.10840v2)
- ALGOGEN: rendering success rate; algorithm correctness from an LLM-as-judge rubric (0–50 rescaled to 0–100); AES from Code2Video's aesthetic scorer (five dims, 0–20 each, averaged over sampled frames, including "Element Layout" and "Visual Consistency"). No explicit overlap-rate metric — [ALGOGEN HTML](https://arxiv.org/html/2605.12159)
- ManimAgent: human Pass@1 (blind binary usability on the first attempt), human quality (mean of five 1–5 Likert dims), and reflection rounds. The VLM score (0–100) is "auxiliary diagnostic only" — [ManimAgent HTML](https://arxiv.org/html/2606.30296v3)
- CodeReel's build verdict includes text overlap, reading time, subtitle timing, blank/dark frames, resolution and determinism checks (presented as existing build checks, not new metrics) — [CodeReel HTML](https://arxiv.org/html/2611.22967)
- EcoVid (known paper; snippet only, not re-read): defines a static-frame defect rate covering text overlap, shape occlusion and canvas overflow, measured by an independent 15 Hz layout probe — [EcoVid PDF](https://arxiv.org/pdf/2611.40472) (search-snippet level; verify)
- AnimWeb-Bench [abstract-only]: Static Appearance Fidelity (structure, text, color, visual similarity on aligned keyframes) and Animation Fidelity (cross-frame component tracking of position/size/velocity/appearance) — [abs](https://arxiv.org/abs/2611.09769)

### Inferences
- For AniMind, the declarative spec gives exact bounding boxes, so a FrontierVideo/EcoVid-style geometric check (overlap, out-of-frame, minimum font size, minimum on-screen time) can be computed exactly from the spec or from Manim mobject bounds rather than from pixels. That is more defensible than an SSIM/CLIP-style similarity, which needs reference videos AniMind doesn't have.
- FrontierVideo's framing control (total 100 → 95.46 while the framing subset fell to 21.94) argues for reporting layout defects as their own metric, not folded into an aggregate.

### Gaps
- No 2026 paper found publishes a standard, reusable "layout defect rate" for Manim that others have adopted. Each paper defines its own.

## Q3. How well do VLM judges agree with humans?

### Takeaway
It depends heavily on the question format. Binary, question-specific VLM checks against a known spec reach roughly 84–88% raw agreement with humans (SimuScene), and multi-judge panels rank systems almost perfectly (ρ≈0.98). Holistic per-video VLM quality scores for educational Manim animations can be uncorrelated or even negatively correlated with humans (ManimAgent: r = −0.17, κ = −0.07). Humans also disagree among themselves on holistic usability (ManimAgent Fleiss' κ = −0.01).

### Cited Findings
- SimuScene: the VLM judge Qwen2.5-VL-72B-Instruct agrees with humans 87.8%. Qwen3-VL-235B-A22B 84.3%, InternVL-3.5 83.4%, GLM-4.6V 84.5%. A text-only LLM judge (no rendering) reached 69.1%. Protocol: two annotators reviewed 2,136 rendered videos with 87% inter-annotator agreement, disagreements resolved by discussion — [SimuScene HTML](https://arxiv.org/html/2602.10840v2)
- ManimAgent: VLM vs human on n = 37 paired videos: Pearson r = −0.17, Spearman ρ = −0.20, Cohen's κ = −0.07. Among 54 blind raters, Fleiss' κ for usability = −0.01 with 59.4% full agreement. ICCs for the five Likert dims: 0.24, 0.00, 0.10, 0.33, −0.09. Quotes: "using VLM scores as the headline metric would risk evaluator leakage"; "VLM–human agreement is weak, VLM scores are used only for repair and memory writing" — [ManimAgent HTML](https://arxiv.org/html/2606.30296v3)
- VibeVideoBench: system-rank Spearman ρ between humans and judges: J1 0.98, J2 0.80, J3 0.90, panel mean 0.98. Pairwise agreement: J1 70.5%, J2 73.3%, J3 69.6%, mean 73.3%. Agreement rises from 63% (score gap <0.2) to 86% (gap ≥0.5). Human review confirms 86.5% of consensus visual-failure judgments. Inter-panel video-level Pearson r is only 0.44–0.50; check-level agreement 91–95% with Cohen's κ 0.42–0.54 — [VibeVideoBench HTML](https://arxiv.org/html/2610.35864)
- TikZ visual verification: imperfect LLM/tool-augmented verifiers reach "an F1-score of up to 0.815" on whether an edit was applied [abstract-only] — [abs](https://arxiv.org/abs/2606.15693)
- FrontierVideo reports no human-vs-VLM agreement. Cohen's κ for its Creation VLM judge is future work — [FrontierVideo HTML](https://arxiv.org/html/2611.39988v1)
- Adjacent (search-snippet only, not opened): SketchVLM 2604.22875 reports human–VLM agreement of about 0.51; ImagenWorld 2603.27862 reports that VLM judges under-penalize visual defects — [SketchVLM](https://arxiv.org/pdf/2604.22875), [ImagenWorld](https://arxiv.org/pdf/2603.27862) (unverified detail)

### Inferences
- AniMind's vision-QA node is more trustworthy if it asks narrow, binary, spec-grounded questions ("is label X fully inside the frame?", "does text A overlap shape B?") than if it asks for a holistic 1–10 quality score. This mirrors SimuScene's question-based design and the TikZ paper's finding that feedback must "precisely identify image issues".
- AniMind should not report its own VLM-QA pass rate as a headline quality metric. ManimAgent's "evaluator leakage" argument applies directly, because the same VLM both drives repair and would grade the output.
- Holistic human ratings of "usability" may have near-zero inter-rater reliability (ManimAgent). Defect-level binary labels are likely to reach higher κ (VibeVideoBench check-level κ 0.42–0.54 among judges; SimuScene 87% inter-annotator).

### Gaps
- No paper found measures a Qwen3-VL-class (or "qwen3.8") judge specifically on Manim layout-defect detection against human labels. The SimuScene numbers for Qwen3-VL-235B (84.3%) are the closest.

## Q4. What a minimal credible evaluation for a student project would look like

### Takeaway
The 2026 papers point to this design: a fixed topic set (25–40 topics is common in human-scored subsets), binary defect labels from ≥2 independent human annotators with reported κ, cheap programmatic metrics (render success, repair rounds, geometric defect counts, tokens/time), and VLM-QA treated as a system component checked against human labels, not as the judge.

### Cited Findings (design precedents)
- Small human-scored sets are accepted at top venues: ManimAgent (EMNLP 2026) uses a 25-task human-scoring subset, 33 probe tasks and n = 37 paired videos for agreement — [ManimAgent HTML](https://arxiv.org/html/2606.30296v3)
- Two-annotator protocol with a reported agreement rate (87%) and discussion-based adjudication — [SimuScene HTML](https://arxiv.org/html/2602.10840v2)
- ManiBench's designed-but-unused protocol: two reviewers per output, a third to resolve disagreements above 0.15, and Krippendorff's α — [ManiBench HTML](https://arxiv.org/html/2603.13251)
- Binary checks with an explicit "unknown/n/a" option and timestamped evidence (VibeVideoBench L2), scored as #pass/(#pass+#fail) — [VibeVideoBench HTML](https://arxiv.org/html/2610.35864)
- Report process metrics alongside quality: reflection/repair rounds, tokens and minutes per task (ManimAgent: 36–38K LLM + 20–23K VLM tokens, 19–31 min per task) — [ManimAgent HTML](https://arxiv.org/html/2606.30296v3)
- Bootstrap the ranking stability (FrontierVideo: 10,000 bootstrap resamples) — [FrontierVideo HTML](https://arxiv.org/html/2611.39988v1)
- Report a framing/layout subset separately, because aggregates hide layout failures (100 → 95.46 total vs 21.94 framing subset) — [FrontierVideo HTML](https://arxiv.org/html/2611.39988v1)

### Inferences (proposed protocol for AniMind; synthesis, not from any one paper)
- Topics: about 30 topics across 3–4 subjects (e.g., math/physics/CS/algorithms), fixed before running, with 2–3 hard layout cases (long equations, dense labels).
- Conditions (ablation): (a) direct LLM→Manim code; (b) spec→compiler without QA; (c) spec→compiler + vision QA + Fixer. Optionally (d) gpt-oss-20b vs 120b as the spec writer.
- Per-scene binary defect rubric (human-labelled): text overlap; element occlusion; out-of-frame/overflow; illegible text (too small/low contrast); wrong or missing content vs storyboard; LaTeX/render artifact; timing too fast to read; visual-narration mismatch. Each label is yes/no/n.a.
- Two annotators label all scenes independently. Report Cohen's κ per defect type (or Krippendorff's α if >2 raters) and adjudicate disagreements. ManimAgent shows holistic Likert scores can give κ≈0, so keep holistic quality as a secondary measure.
- Use VLM-QA as a detector: report its precision/recall/F1 per defect type against the adjudicated human labels (cf. TikZ verifier F1 up to 0.815; SimuScene 84–88% agreement).
- Automatic metrics: render success rate, first-pass render rate, mean repair rounds, a geometric overlap/overflow count from compiled mobject bounding boxes, tokens and wall-clock per video, and Groq rate-limit failures.
- Statistics: paired comparisons per topic (McNemar for binary defects, Wilcoxon for counts), with bootstrap CIs. With n≈30 topics, report effect sizes and CIs rather than p-values alone.

### Gaps
- No 2026 paper gives a validated, published defect taxonomy specifically for Manim layout with per-category human κ. AniMind's rubric would need to be justified from the categories above (ManimAgent axes; CodeReel and EcoVid check types).

## Q5. Which open or cheap models are best for Manim/diagram code and for vision critique; evidence on gpt-oss and Qwen3

### Takeaway
Frontier closed models lead every 2026 code-to-video benchmark (Claude Opus 5.5, GPT-6.x). Among open/cheap models, DeepSeek-V4.1-Flash, GLM-5.3 and Kimi K3 are the strongest agentic video coders. Qwen3-235B, DeepSeek-V3.1 and GLM-4.6 succeed reliably when a structured intermediate representation and deterministic renderer are used (ALGOGEN). The only direct gpt-oss evidence (SimuScene) puts gpt-oss-120b mid-pack in non-thinking mode, about equal to Qwen3-235B and DeepSeek-V3.1 and clearly behind GPT-5/DeepSeek-R1, with gpt-oss-20b a step lower. For vision critique, the open models with measured human agreement are Qwen2.5-VL-72B (87.8%), GLM-4.6V (84.5%) and Qwen3-VL-235B-A22B (84.3%).

### Cited Findings
- SimuScene Accuracy (Avg@8 / Pass@8): GPT-5-medium 20.5 / 59.9; DeepSeek-R1-0528 21.5 / 52.7; o4-mini 17.2 / 42.5; o3 15.9 / 45.2; Qwen3-235B-A22B 15.1 / 41.0; DeepSeek-V3.1* 14.5 / 40.7; GPT-oss-120b* 14.0 / 37.4; Gemini-2.5-pro 12.7 / 37.4; Qwen3-32B 11.1 / 30.5; GPT-oss-20b* 10.5 / 32.0. (*non-thinking mode) — [SimuScene HTML](https://arxiv.org/html/2602.10840v2)
- ALGOGEN with a declarative trace + deterministic renderer: Qwen3-235B 199/200, DeepSeek-V3.1 200/200, GLM-4.6 200/200. Qwen3 pass@1 without repair is 89.5%, and repair (≤3 rounds) lifts the average from 91.0% to 99.5% — [ALGOGEN HTML](https://arxiv.org/html/2605.12159)
- ManimTrainer (known paper; model evidence only, v2 31 Aug 2026), base vanilla VS/RSR: Qwen 3 Coder 30B (A3B) 59.2/66; SeedCoder 8B 60.3/67; Qwen 3 14B 57.1/64; Qwen 2.5 Coder 7B 42.0/46; Qwen 3 8B 29.7/33; GPT-4.1 reference 68.6/77. Render-in-the-loop with docs (RITL-DOC), untrained: Qwen 3 Coder 30B 77.7/87, Qwen 3 8B 51.4/58. Best: Qwen 3 Coder 30B + GRPO + RITL-DOC ×3 rounds 85.7 VS / 94% RSR vs GPT-4.1 ×3 at 82.8 / 94%. gpt-oss is not evaluated — [2604.18364 HTML](https://arxiv.org/html/2604.18364)
- ManiBench (known paper; model evidence only), zero-shot executability: Claude-Sonnet-4 .667; Kimi-K2.5 .667; Gemini-2.5-Pro .333; Qwen3.5-Plus .333; Qwen3-235B-A22B .250; DeepSeek-R1-0528 .139 (VCER .806, attributed to reasoning-token extraction failures); Llama-3.1-8B .083; Gemma-3-27B .000. Only 12 pilot problems — [ManiBench HTML](https://arxiv.org/html/2603.13251)
- VibeVideoBench L2 strict / human Elo: GPT-6 Astra 74.5% / 1242; Claude Opus 5.5 76.3% / 1203; Claude Sonnet 5.5 67.0% / 1121; DeepSeek-V4.1-Flash 57.6% / 1022; Gemini 4 Argon 55.2% / 1081; Kimi K3 46.3% / 997; GPT-5.6 Sol 39.0% / 705; GLM-5.3-Flash 33.5% / 905; Gemini 3.8 Flash 26.6% / 723. gpt-oss not mentioned — [VibeVideoBench HTML](https://arxiv.org/html/2610.35864)
- FrontierVideo overall: GLM 5.3 38.7, DeepSeek V4.1 Flash 29.8, Kimi K3 27.8 (open/cheap tier), vs Claude Opus 5.5 60.9 — [FrontierVideo HTML](https://arxiv.org/html/2611.39988v1)
- Vision critique: SimuScene judge agreement Qwen2.5-VL-72B 87.8%, GLM-4.6V 84.5%, Qwen3-VL-235B-A22B 84.3%, InternVL-3.5 83.4% — [SimuScene HTML](https://arxiv.org/html/2602.10840v2). TikZ study: feedback added "11 to 20 additional perfect customizations" for Qwen3-VL-30B-A3B-Instruct [abstract-only] — [abs](https://arxiv.org/abs/2606.15693)
- ManimAgent weak-VLM ablation (Step-3.7-Flash replacing the GPT-5.5-family reviewer): Pass@1 80.0 vs 84.9, human quality 3.42 vs 3.88 — [ManimAgent HTML](https://arxiv.org/html/2606.30296v3)
- General gpt-oss coding (not Manim): one independent evaluation reports HumanEval 87% (120B) vs 73% (20B) [search snippet; not opened] — [2508.12461](https://arxiv.org/pdf/2508.12461v2)

### Inferences
- gpt-oss-120b is a reasonable free-tier choice but not best in class for raw animation code (≈ Qwen3-235B and DeepSeek-V3.1 in SimuScene, non-thinking mode). Because AniMind has the LLM write a declarative spec instead of raw Manim, the relevant evidence is ALGOGEN's: with a structured IR and deterministic renderer, open models reach about 99–100% success. That supports AniMind's design choice more than model choice.
- gpt-oss-20b trailed 120b in SimuScene (10.5 vs 14.0 Avg@8), so using 20b for the critical spec-writing step is likely to cost quality. It is better suited to cheaper roles (classification, small repairs).
- A weaker reviewer VLM costs some human-rated quality (ManimAgent: 3.88 → 3.42), so the choice of vision model matters even when the generator is fixed.

### Gaps
- I found no 2026 paper that evaluates "qwen3.8-27b" (or any Qwen3.x ~27B VLM) for rendered-frame critique. I could not confirm this exact model name on any paper page; the Qwen3.8 family appears only as Qwen3.8-Omni-Flash, an audio judge in VibeVideoBench.
- No paper evaluates gpt-oss in thinking/high-reasoning mode on Manim. SimuScene used non-thinking mode.

## Q6. Usable open-source code and datasets

### Takeaway
Directly reusable: Code2Video (MIT; MMMC benchmark plus TeachQuiz and aesthetic eval scripts), ManimTrainer/ManimBench (417 samples, 100-sample test set), ManiBench (GitHub + HF), FrontierVideo (GitHub + HF) and ManimAgent's Paper2Manim repo. ManimData (from ManimCode) has no release link on its arXiv page. ALGOGEN code is "planned".

### Cited Findings
- Code2Video: MIT license; code in `src/`, prompts in `prompts/`; MMMC benchmark on Hugging Face; `eval_TQ.py` (TeachQuiz) and `eval_AES.py` (aesthetic/structural); "layout refinement with anchors"; README's best results use Claude-4-Opus + gemini-2.5-pro; about 2.5k stars; latest dated entry 2026.08.23. Whether it supports OpenAI-compatible endpoints like Groq is unconfirmed — [GitHub](https://github.com/showlab/Code2Video)
- ManimTrainer: code at https://github.com/SuienS/manim-trainer; ManimBench 417 samples with a 100-sample held-out test set; ManimCE 0.19.0 — [2604.18364 HTML](https://arxiv.org/html/2604.18364)
- ManiBench: https://github.com/nabin2004/ManiBench and HF `nabin2004/ManiBench` (12 pilot problems) — [ManiBench HTML](https://arxiv.org/html/2603.13251)
- ManimAgent: https://github.com/jwj1342/Paper2Manim (not opened) — [ManimAgent HTML](https://arxiv.org/html/2606.30296v3)
- FrontierVideo: https://github.com/FrontierVideo/FrontierVideo; HF dataset `FrontierVideo/frontiervideo-media-public` — [FrontierVideo HTML](https://arxiv.org/html/2611.39988v1)
- VibeVideoBench: only the project site vibevideobench.github.io is linked — [VibeVideoBench HTML](https://arxiv.org/html/2610.35864)
- ManimCode/ManimData (24,034 render-verified records per search snippet): the arXiv abs page (v1, 5 Nov 2026) lists no code, weights or dataset link — [abs](https://arxiv.org/abs/2611.08294)
- ALGOGEN: code/dataset "planned" for release under MIT; project page https://algenlab.github.io/algogen/ — [ALGOGEN HTML](https://arxiv.org/html/2605.12159)
- AnimWeb-Bench: https://starry1001.github.io/AnimWeb-Bench-website/ — [abs](https://arxiv.org/abs/2611.09769)

### Inferences
- For a GPU-less student project, the most usable assets are Code2Video's MMMC topic list and eval scripts (as a shared topic set and a comparison point) and ManimBench's 100-sample test set (render-success comparisons against published Qwen/GPT-4.1 numbers). Both run without training.
- ALGOGEN's RSL/VTA ideas can be adopted from the paper even if its code isn't released.

### Gaps
- No dedicated, published "Manim layout library" (auto-layout or anti-overlap package) was found in 2026 papers. Layout is handled inside each system (Code2Video anchors, ALGOGEN RSL, EcoVid geometry feedback, SGA scene graphs).
- I did not verify whether ManimData has since been released on Hugging Face or GitHub outside the arXiv page.
