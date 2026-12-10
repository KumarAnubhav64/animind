# Critique and Repair Loops for LLM Code That Renders Graphics or Animation

Scope: how to critique rendered output and repair the generating code without breaking it, read against AniMind's setup. In AniMind a Qwen3.8-27B VLM reviews 3 frames and returns free-text issues. A gpt-oss-20b Fixer then rewrites the raw Manim code. A deterministic compiler produced that code from a declarative spec, so after a fix the spec no longer matches the code. In the live run the critiques were accurate, but the Fixer produced syntax errors twice and the scene failed after 5 renders.

Source handling:
- All six papers were fetched in full from arXiv HTML on 2026-12-10. Every finding below comes from the full text (body, tables or appendix) unless it is marked **[abstract-only]**.
- Inline math values were recovered from the HTML `alttext`.
- The linked repos were not opened: github.com/agentic-loops-x/Reels-RSI, github.com/guopeiming/plot_to_code_refine and github.com/SuienS/manim-trainer.

Source keys:
- [ManimCode] Liang & Liao, "ManimCode: Learning Visual Self-Correction for Educational Animation", arXiv 2611.08294v1, 5 Nov 2026. https://arxiv.org/html/2611.08294
- [StructCritic] Z. Yang, "When Visual Critique Helps and Hurts: Structured Feedback for Scientific Plot Generation", arXiv 2611.38442v1, 28 Nov 2026. https://arxiv.org/html/2611.38442
- [VCD] Guo et al., "Simple Test-Time Refinement for Plot-to-Code Generation via Visual-Code Diagnostics", arXiv 2611.10840v1, 7 Nov 2026. https://arxiv.org/html/2611.10840
- [VibeVideo] Zheng et al., "VibeVideoAgent: Closing the Perceptual Loop for Code-Driven Video Generation", arXiv 2611.34237v1, 25 Nov 2026. https://arxiv.org/html/2611.34237
- [ReelsRSI] W. Lin, "Reels-RSI: Program-Level Self-Improvement for Code-Rendered Explainer Videos", arXiv 2610.14495v1, 10 Oct 2026. https://arxiv.org/html/2610.14495
- [ManimTrainer] Rammuni Silva et al., "Training and Agentic Inference Strategies for LLM-based Manim Animation Generation", arXiv 2604.18364v2, revised 31 Aug 2026. https://arxiv.org/html/2604.18364

---

## Q1. At what level should repair happen: whole-file rewrite, localized patch, or the higher-level spec?

### Takeaway
Two papers measure the trade-off directly, and both favor localized repair:
- In plot-to-code, localized OLD/NEW patches guided by code-region TODO markers beat Best-of-N regeneration, self-debug and multi-agent full-program refinement, at about 1/6 of the multi-agent token cost.
- In code-driven video, whole-script rewrites by Claude Sonnet 5.5 cut rubric compliance even as perceptual scores rose. Small patches by Claude Opus 5.5 and GPT-6 Astra improved both.

Full-file rewrites do work in ManimCode, but only once the 4B Reviser has been trained on about 47k repair and revision trajectories. No paper tests repair by editing a higher-level declarative spec. The closest evidence is Reels-RSI fixing defects "in the tool rather than patched in the reel".

### Cited Findings
**Localized patches in plot-to-code [VCD]**
- **Method.** VCD's generator "performs localized patch-based refinement instead of full-program regeneration" (§3). The prompt says "Return only the code segments that need to be modified, not the complete code", using `—OLD—/—NEW—` pairs (Appendix C, Fig. 9). Localization is given as inserted comments: `# TODO: Add extra code in the next line`, `# TODO: Modify the following <number> lines` and `# TODO: Delete the following <number> lines` (Fig. 8). — [VCD](https://arxiv.org/html/2611.10840)
- **Results with Qwen3-VL-8B as generator on ChartMimic (Table 1).** Visual score L: Vanilla 66.2, Best-of-N 66.9, Self-debug 67.6, Multi-agent 70.3, Ours-RL-2B 73.4. Execution rate E: 77.8 → 90.0 with Ours-RL-2B. With GPT-4o as generator, L: Vanilla 81.6, Best-of-N 82.7, Self-debug 83.4, Multi-agent (reported from METAL) 86.5, Ours-RL-2B 87.6. — [VCD](https://arxiv.org/html/2611.10840)
- **Cost (Table 2).** Best-of-N (GPT-4o): L 82.7, 3,047.6 tokens. Multi-agent (GPT-4o): L 86.5, 11,264.0 tokens. Ours (Qwen3-VL-2B verifier): L 87.6, 1,859.3 tokens. The authors say whole-program regeneration causes "substantial inference cost" and "accumulated error propagation" (§1). — [VCD](https://arxiv.org/html/2611.10840)
- **Localization vs. category (Table 4 ablation, Qwen3-VL-8B, ChartMimic).** Visual-category signal only: E 84.2, L 70.7. Code localization only: E 86.5, L 72.2. Both: E 90.0, L 73.4. "code localization leads to stronger gains than visual-only signals … visual signals identify what is wrong, while code localization specifies where to fix." — [VCD](https://arxiv.org/html/2611.10840)

**Edit granularity in code-driven video [VibeVideo]**
- **Opus (small patches), §4.2 and Table 2.** "Claude Opus 5.5 checks selectively and makes small patches (+0.48 pp L2, +0.40 L3). It edits after 77.4% (171/221) of failed checks and resolves 58.3% (88/151) of dual-clock rechecks with the least coding output." — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Astra (local diffs over many versions).** "GPT-6 Astra … has the highest dual-clock resolution rate (65.6%, 419/639); its output tokens are spread over 7.0 versions (≈25.7k each) as local diffs that fix missed rubric items and leave working code alone." — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Sonnet (whole-script rewrites).** Sonnet gains +0.13 L3 but loses 1.75 pp L2. It "resolves only 42.5% (34/80) of its revision comparisons, because it often rewrites whole rendering scripts instead of patching single functions. The rewrites improve pacing and sync but lose secondary static details (95.87% → 92.37% Argon L2)." — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Authors' conclusion.** "Perceptual feedback thus improves rubric compliance and perceptual quality together only when the agent keeps its edits local" (§4.2). The abstract says edit granularity "governs the trade-off between rubric adherence and perceptual quality." — [VibeVideo](https://arxiv.org/html/2611.34237)

**Full-file rewrites in Manim [ManimCode, ManimTrainer]**
- **ManimCode's Reviser rewrites the whole file.** "The Reviser rewrites the full program" (§3.2; Table 7: "rewrites the full program from the error or the critique"). Trained this way, a 4B model reaches 96.6% / 97.0% render success (RS) on ManimData-test / ManimBench. The same untrained 4B model in the same loop reaches 52.6% / 82.0% (Table 2). — [ManimCode](https://arxiv.org/html/2611.08294)
- **ManimCode's example revisions are small.** In Fig. 5, "the Reviser turns its critique into a small code edit": it moves a table down to clear an overlap with the title (§5.4). — [ManimCode](https://arxiv.org/html/2611.08294)
- **ManimTrainer's RITL regenerates the full program.** RITL feeds back "the last ten lines of the render error log" and regenerates (`c_{k+1} ← M(p)`, "Regenerate code", Algorithm 1). Extra loops lower CodeBERTBLEU for Base and SFT models, "indicating that they encourage the model to add fixes to the initial code, which may not be the most ideal way to generate that particular code" (§4.3.2). — [ManimTrainer](https://arxiv.org/html/2604.18364)

**Fixing at the program or tool level [ReelsRSI]**
- **Targeted edits.** Table 1 lists "Targeted edit: change one value, re-render one frame" for program-rendered reels, against "regenerate" for pixel generation. — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Fix where the defect originates.** The two reviewed reels "exposed thirteen defects in the tool and the skill … each fixed in the tool rather than patched in the reel, which is the point of recording where a fix went" (§5.2). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Proposer cannot touch the deterministic layer.** The L3 proposer may edit only the skill text and "is told to record tool defects it discovers in a separate file for a developer rather than work around them in prose" (§4.4). It traced a broken 16:9 board to "a hard-coded portrait canvas in the shipped kit — a code defect, reported in its tool-bug file and fixed by hand" (§5.5). — [ReelsRSI](https://arxiv.org/html/2610.14495)

### Inferences
- AniMind's Fixer rewrites compiler-generated raw code. That combines Sonnet's coarse-rewrite pattern with the drift that Reels-RSI avoids by fixing upstream. The defects seen in the live run ("unfilled outlines", "missing water rectangle", "arrows detached") are the kind a compiler controls through fill, presence and anchoring. Repairing at the spec or compiler level would keep spec and code consistent and would avoid free-form Python generation, which is where the syntax errors came from.
- Where raw-code repair stays, the evidence favors two things. First, localization: mark the region, for example with TODO comments next to the mobject construction the compiler emitted. Second, OLD/NEW patch output instead of a full-file rewrite. These come from VCD Table 4 and VibeVideo Table 2.

### Gaps
- No paper compares "edit the declarative spec and recompile" with "edit the generated code". The spec-level recommendation is inference only.
- No paper reports syntax-error rates of patch-style versus full-rewrite fixers.

---

## Q2. How should critique be structured to be actionable?

### Takeaway
The useful structures across the papers share three features:
1. Separate what the critic observed from the edit it instructs (describe-then-instruct).
2. Tie each issue to a category that maps onto a code region (data, local style or global layout), or to a localized code region directly.
3. Phrase checks as one explicit, quotable, observable claim with required evidence and an "uncertain" outcome, not as open-ended commentary.

Trained small localizers clearly outperform untrained large ones at pointing to the right code.

### Cited Findings
**Describe-then-instruct critique [StructCritic]**
- **Format.** The critic must answer in two sections. **VisualImagination** "describes the figure, separates satisfied from missing or incorrect requirements, and identifies likely code causes". **RevisionInstruction** "specifies repairs and what should be preserved" (§3.3). The prompt includes "Preserve correct parts of the current code when possible" and "If the current chart already satisfies a requirement, say to keep that part unchanged" (Appendix B.2). — [StructCritic](https://arxiv.org/html/2611.38442)
- **Why it helps.** "The interface makes it easier to inspect whether a bad repair originated in perception or in the decision to intervene" (§1). — [StructCritic](https://arxiv.org/html/2611.38442)
- **Results on MatPlotBench (Table 1, rubric score, GPT-5.4 judge).** Free-form MatPlotAgent critic vs. structured critic:

  | Backbone | Free-form (MPA) | Structured | Change |
  |---|---|---|---|
  | GPT-5.4-mini | 78.93 | 80.11 | +1.18 |
  | Gemini 3 Flash | 70.02 | 78.43 | +8.41 |
  | Claude Haiku 4.5 | 76.87 | 77.49 | +0.62 |

  - Bootstrap 95% intervals on all 100 paired differences: GPT-5.4-mini [-1.57, 3.73], Gemini [5.28, 11.58], Claude [-1.24, 2.75]. "Only Gemini's interval excludes zero" (§5).
  - On the 70-example held-out remainder, Gemini gains +8.81 [5.33, 12.38] (Table 2).

  — [StructCritic](https://arxiv.org/html/2611.38442)
- **Cost.** The structured prompt "used 59–90 more input tokens on average but shorter responses, reducing mean total tokens, latency, and estimated per-call cost for all three backbones". Claude Haiku 4.5 example: 4768.3 → 3734.9 tokens and 12.97 s → 8.82 s per call (Table 6). — [StructCritic](https://arxiv.org/html/2611.38442)
- **What kind of error it catches.** It helps most where "values, hierarchy, or geometry are wrong" in plausible-looking figures. Example: case 19, a stacked-bar/table value mismatch (+39.35). "advice to 'improve the visualization' is less actionable than an explicit account of what the rendered figure shows and which query requirement it violates" (§5.1). — [StructCritic](https://arxiv.org/html/2611.38442)

**Category plus code localization [VCD]**
- **Four categories that map onto code sections.** The categories are compiler failure, data error, local style error and global layout/style error. "these three categories of plot errors directly correspond to errors in the code" (data loading, core plotting calls, global elements), "enabling efficient localization of code errors from plot errors" (Appendix A.1). — [VCD](https://arxiv.org/html/2611.10840)
- **Localization format.** The verifier marks the region with TODO comments rather than line indices because they are "more robust for the generation paradigm of MLLMs" (§3.1.2). — [VCD](https://arxiv.org/html/2611.10840)
- **Diagnostic accuracy (Table 6).** PEF = visual-error F1; CEP / CER / CEF = code-localization precision / recall / F1.

  | Verifier | PEF | CEP | CER | CEF |
  |---|---|---|---|---|
  | Qwen3-VL-2B (untrained) | 70.5 | 50.2 | 20.1 | 28.7 |
  | Qwen3-VL-32B (untrained) | 74.7 | 59.4 | 40.9 | 48.4 |
  | Ours-SFT-2B | 80.8 | 65.8 | 62.1 | 63.9 |
  | Ours-RL-2B | 87.2 | 73.2 | 80.7 | 76.8 |

  "untrained models exhibit imbalanced precision and recall in code localization, indicating unreliable and incomplete diagnostic signals." — [VCD](https://arxiv.org/html/2611.10840)

**One claim per check, with required evidence [VibeVideo]**
- **check_requirement.** "Open-ended VLM critiques tend to comment on aesthetics nobody asked about and to overlook subtle constraints, especially on cross-modal timing. check_requirement instead tests one explicit observable claim … together with its quoted source and required modalities" (§3.3). Verdicts are pass, fail or uncertain. If the required modality evidence is missing, the verdict is "deterministically downgraded to uncertain" (Appendix C). — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Findings are grounded.** Each Finding "contains a typed verdict, a short summary, and evidence localized by time interval, modality, and normalized box" (§3.1). — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Ablation (Table 3).** "Without check_requirement … L2 drops by 1.15 pp (1.73 pp under Argon), and CL and VA each fall by 0.15." — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Quoted requirement vs. the agent's own paraphrase (Appendix H).** In the Farewell beat, the agent's self-written observable ("draped on it") failed, but the verbatim brief quote ("Beside an empty chair, place P's coat") was satisfied. "Because check_requirement keeps both strings, the agent keeps the Farewell staging that follows the prompt." — [VibeVideo](https://arxiv.org/html/2611.34237)

**Scored review plus deterministic layout diagnostics [ManimCode]**
- **Reviewer output.** The Reviewer "scores request alignment, content completeness, visual clarity, and animation quality from 1 to 5 and writes a critique of specific defects, including non-geometric ones such as missing content" (§3.2). — [ManimCode](https://arxiv.org/html/2611.08294)
- **Separate layout checker.** It reads object positions at animation pauses and reports "objects outside the frame, overlapping text, and labels too small to read". The Reviser input includes "error or critique, layout diagnostics when available, and API cards" (§3.2, §4.1). — [ManimCode](https://arxiv.org/html/2611.08294)
- **Frames reviewed.** Reviews use 8 uniformly sampled frames (Table 7). — [ManimCode](https://arxiv.org/html/2611.08294)

### Inferences
- AniMind's free-text issue list from 3 frames is the "free-form critic" condition that StructCritic and VCD improve on. Cheap upgrades, all without training:
  - a two-part output (observed state / required edit plus what to preserve);
  - an issue category per finding;
  - a pointer to the object the issue concerns, such as a spec object id or mobject variable;
  - an explicit "uncertain" verdict.
- Because AniMind owns the compiler, it can map each spec object to the code lines it emits. That gives VCD-style localization for free, with no trained verifier.
- ManimCode reviews 8 frames. AniMind's 3 frames may miss transient defects; see Q4.

### Gaps
- None of the papers measures how much each structural element (categories, localization, preserve-list) contributes inside a Manim or animation loop. VCD's ablation is on matplotlib.

---

## Q3. When does critique hurt, and what rules decide whether to apply an edit?

### Takeaway
Critique hurts mainly through over-intervention on outputs that were already good, more than through misperception. In StructCritic, 13 of 17 inspected degradations were intervention or repair failures and 3 were perception failures. It also hurts when:
- the fixer model cannot revise code reliably (ChartMaster-7B degraded under every feedback strategy, even with gold diagnostics);
- judge errors or position bias propagate into memory or acceptance decisions.

Simple binary "don't revise" gates lose the biggest wins. What works in practice is to keep the best-scored candidate with non-regression constraints, use order-swapped pairwise comparisons, verify that the specific defect is resolved, and allow "uncertain" instead of guessing.

### Cited Findings
**Over-editing good outputs [StructCritic]**
- **Gains depend on how bad the draft was (Table 4, by legacy-score bucket).** Gemini: 0–20 bucket +12.45 (n=20), 20–40 +16.65. GPT-5.4-mini: 20–40 +8.52 but 40–60 −3.17 and 60+ −0.13. Claude: 40–60 −1.23 and 60+ −0.68. — [StructCritic](https://arxiv.org/html/2611.38442)
- **Mechanism.** "a detailed list of small concerns gives the repair model permission to rewrite fragile data or layout code … The failure is therefore often a mismatch between the importance of an observation and the scope of the resulting edit, not simply a failure to see the image" (§5.2). Case 14: already-close histograms degraded by −26.60. Case 88: "Local sunburst styling issue became a brittle repair failure", −76.15 (Table 7). — [StructCritic](https://arxiv.org/html/2611.38442)
- **Perception vs. intervention.** "Of 17 degraded cases … 13 mainly to intervention or repair, three to perception or diagnosis, and one to an ambiguous requirement plus harmful repair … All 10 easy-degraded cases fall in the intervention/repair category" (§5.3). The authors flag these as selected cases "not population frequencies". — [StructCritic](https://arxiv.org/html/2611.38442)
- **A no-revision gate is a negative result (§5.4, 30 diagnostic cases, GPT-5.4-mini).** The gate raised the easy-degraded group from 76.34 to 79.08, but lowered the hard-improved group from 74.80 to 63.38 and the overall mean from 63.72 to 62.19. "An added edit-minimization instruction lowered the overall mean further to 60.69. Among 10 hard-improved cases, the gate suppressed two needed repairs and under-scoped three structural repairs." A useful gate "would need to balance the risk of modifying a good plot against the expected benefit of a substantial repair". — [StructCritic](https://arxiv.org/html/2611.38442)

**Fixer cannot revise [VCD]**
- **ChartMaster-7B (Table 3).** "On ChartMimic, Ours-RL-2B reduces execution success from 93.7 to 71.9 and visual similarity (L) from 79.4 to 63.4 … self-debug, multi-agent refinement, and untrained verifiers also degrade performance." — [VCD](https://arxiv.org/html/2611.10840)
- **Gold diagnostics do not help.** "Even with this accurate feedback [human-annotated gold diagnostics], the model still fails to correct the identified errors in the inspected cases … effective test-time refinement requires a generator that can reliably translate diagnostic feedback into correct code edits" (§4.3). — [VCD](https://arxiv.org/html/2611.10840)

**Acceptance and rollback rules [ManimCode]**
- **Acceptance.** A candidate replaces the best "only if it improves the mean score without substantially reducing request alignment or content completeness" (§3.2). Table 7 makes this concrete: "Mean score increases; request alignment and content completeness drop by at most 0.5". — [ManimCode](https://arxiv.org/html/2611.08294)
- **Revision base.** "Latest candidate, unless it lost more than 0.5 in request alignment or content completeness relative to the best" (Table 7). — [ManimCode](https://arxiv.org/html/2611.08294)
- **Oscillation example.** One revision moved a list down to clear a progress bar but pushed it past the bottom edge. The next moved it back up and restored the overlap. "Keeping the best-scored candidate stops a regression from replacing a better version, but it cannot repair a defect that the Reviser leaves behind" (§5.4). — [ManimCode](https://arxiv.org/html/2611.08294)
- **RL reward design.** "Near-duplicate revisions receive zero reward to discourage trivial changes." Critique-state revisions are "compared with the original in both presentation orders to reduce position bias" (§4.2). — [ManimCode](https://arxiv.org/html/2611.08294)

**Verifying the specific repair [VibeVideo]**
- **compare_media in revision mode.** It "asks whether the issue is resolved or persists, reporting any regressions nearby". A hash guard turns "resolved" into "unchanged" if the bytes did not change, which "catches edits that were never re-rendered" (§3.3). — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Ablation.** Without compare_media, L3 falls to 4.30 and "The share of failed checks followed by an edit drops from 94.0% (47/50) to 78.3% (65/83)". — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Uncertain instead of guessing.** "an uncertain verdict leads the agent to refine the window, frame rate, crop, or modality instead of guessing an edit" (§3.4). — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Guarding against over-editing.** The ablation subset includes a "median-baseline guardrail stratum (6 tasks) … verifying that closed-loop inspection does not over-edit already compliant drafts" (Appendix F). Per-stratum results are not broken out in the text. — [VibeVideo](https://arxiv.org/html/2611.34237)

**Judge errors entering memory or acceptance [ReelsRSI]**
- **False lesson from a misread frame.** A judge saw frames downscaled "until each portrait frame was about 200 pixels wide". It claimed a wrong aspect ratio, and the retrospective model turned that into a false lesson. "Had lessons been accepted automatically, a false constraint would have reached every subsequent reel" (§5.3). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Quality traded for facts.** The judge preferred an evolved playbook whose reels dropped "thirteen baseline facts over six topics" while adding six. "the judge, which sees stills and a storyboard digest, cannot tell" (§5.6, Table 6). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Position-robust acceptance.** The harness now "judges each side only on the votes where it was shown first, its disadvantaged slot" (§5.9). — [ReelsRSI](https://arxiv.org/html/2610.14495)

### Inferences
- For AniMind, the evidence argues for:
  - never accepting a Fixer output that fails to parse or render (keep the previous best);
  - an acceptance rule with non-regression constraints, as in ManimCode Table 7;
  - asking the critic to report severity or scope, so cosmetic issues do not trigger broad rewrites of already-good scenes.
- A blanket "skip critique if the scene looks okay" gate is not supported by the evidence (StructCritic §5.4).
- AniMind's critiques were correct, yet the scene failed. That matches the "intervention/repair" failure mode and the ChartMaster lesson that fixer capability is the bottleneck, not perception.

### Gaps
- No paper measures over-editing rates specifically for Manim scenes.
- No calibrated "edit vs. skip" policy with positive results was found in these six papers.

---

## Q4. How reliable are VLM judges at spotting layout and motion defects, and what complements them?

### Takeaway
VLM judges are moderately reliable when quality gaps are large and unreliable for small gaps. They show strong position bias in pairwise mode, and they miss defects that sparse sampling or downscaling hides. Every strong system pairs the VLM with deterministic checks:
- ManimCode: a layout checker reading object positions;
- VibeVideoAgent: ffprobe/ffmpeg signal probes, crop-before-scale and evidence validation;
- Reels-RSI: static rules over program text plus renderer lint, layout and contrast checks.

The governing principle, from Reels-RSI: "a learned judge may rank; admission to memory requires a deterministic check or a person."

### Cited Findings
**Agreement with humans and judge bias [ManimCode]**
- **Agreement depends on the score gap.** "for VQ gaps of at least 0.5, the annotator agrees with the judge on 79% of decided pairs, compared with only 29% for gaps below 0.25" (§5.4). Overall agreement is 67% [55, 78] (Table 10). Content ordering agrees 69% and presentation ordering 65% (C.4). The evaluation used one annotator on 98 pairs. — [ManimCode](https://arxiv.org/html/2611.08294)
- **Judge and human can diverge at system level.** Against Qwen3.8-27B on ManimData-test, the human win rate for ManimCode was 0.33 (11/2/23) while Gemini's verdict was 14/3/19 (Table 11). — [ManimCode](https://arxiv.org/html/2611.08294)
- **No length bias found.** "Neither the annotator nor the judge showed a detectable preference for longer videos" (C.4). — [ManimCode](https://arxiv.org/html/2611.08294)

**Position bias and insensitivity [ReelsRSI]**
- **Second slot wins.** "the judge picked the candidate 48 of 48 times when it was shown second and 14 of 24 times when it was shown first; over all votes it picked the second-shown reel 81% of the time, and the two other judges 67% and 62%" (§5.9, Table 9). Even under a balanced design, "the second-shown reel was still picked 58% of the time" (§7). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Stable but insensitive rubric.** "Within-reel standard deviation over three re-scores has median 1.3 and maximum 2.7 on the rubric's 20–100 scale". The round's 11–1 verdict "was the slot" (§5.9). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Judges disagree with each other.** Topic-winner agreement between five judge runs is 0.82 (Table 9). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Three verification layers.** Static rules "exact for the pattern they encode, free to run". Dynamic checks (renderer lint, runtime, layout and contrast) "exact for what they cover". Judged assessment is "cheap and informative, and … not to be trusted alone" (§2). — [ReelsRSI](https://arxiv.org/html/2610.14495)

**Perception limits and deterministic probes [VibeVideo]**
- **What a VLM cannot measure.** "Multimodal models cannot detect a corrupt packet …, measure loudness in LUFS, flag a … gap of dead air, or verify a pixel-exact loop from sparse samples". probe_media runs locally with no API calls (§3.3). — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Ablation.** Without probe_media, "L1 drops the most (−2.62 pp), and L3 falls by 0.16 under Argon". — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Small details are lost to downscaling.** "Downscaling a 1080p or 4K frame blurs small labels, subscripts, hand gestures, and 3D contact points". The fix is crop-before-scale (§3.2). — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Known misreads.** The perception model "can misread dense overlapping text or fine 3D depth ordering unless the agent requests a crop or evidence frames" (§5). — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Evidence validation catches hallucinated grounding.** "about 2.0 calls per task are rejected by the deterministic Finding validator because the model's evidence falls outside the excerpt bounds" (out of 12.1 calls per task, Appendix G). — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Sparse sampling misses fast events.** locate_event re-queries at 8 fps when the scan is sparse (<8 fps) "to pin down onsets and cuts" (Appendix A). — [VibeVideo](https://arxiv.org/html/2611.34237)

**Perception failures and layout probes in the other papers**
- **StructCritic.** In the 3 perception failures, "the critic instead accepts a plausible-looking but structurally incorrect chart, so the repair target is wrong from the start" (§5.3). — [StructCritic](https://arxiv.org/html/2611.38442)
- **ManimCode's deterministic layout checker.** It runs at animation pause points and checks for "objects outside the frame, overlapping text, labels too small to read" (Table 7). Related work also notes that "SGA (Lopez et al., 2026) checks scene geometry symbolically before rendering" and "OmniManim … adds a learned layout prior" (§2.2). These two systems are mentioned only and were not read. — [ManimCode](https://arxiv.org/html/2611.08294)

### Inferences
- AniMind's Qwen3.8-27B reviewer is the same model ManimCode used to build its reviews and RL rewards. ManimCode relied on it within a loop that also had a deterministic layout checker and score-based acceptance.
- The three AniMind defect types have deterministic Manim-side checks that need no VLM. All read mobject state at animation pauses, as ManimCode's checker does:
  - "unfilled outlines": `fill_opacity == 0` on shapes the spec says are filled;
  - "missing water rectangle": a spec object with no corresponding mobject in the scene, or one outside the frame;
  - "arrows detached": endpoint distance from the anchor objects above a threshold.

### Gaps
- No paper gives precision/recall for a VLM detecting specific Manim layout defects (overlap, detachment, off-frame) against ground truth.
- No study of how many frames are enough. ManimCode uses 8 and VibeVideo samples adaptively; neither ablates frame count.

---

## Q5. How many repair rounds help before returns diminish?

### Takeaway
Gains are front-loaded:
- VCD's refinement curves rise over 5 iterations, with later iterations making fewer changes.
- ManimTrainer's move from 1 to 3 RITL-DOC rounds adds about 1.5–2.7 VS points and 2–3 RSR points for the best model.
- Reels-RSI reels converge in a median of 2 finalize passes (range 1–6, up to 7 with human review).

Typical budgets are 3 feedback rounds (MatPlotAgent, ManimTrainer RITL-DOC) and 10 renders (ManimCode). Extra rounds can degrade code structure, and loops can oscillate.

### Cited Findings
- **VCD (N=5 iterations).** "we repeat iterative refinement N=5 times" (Appendix D.1). "all methods improve with iterative refinement … later iterations tend to introduce fewer changes, suggesting convergence as major errors are resolved" (§4.3). The untrained Qwen-2B verifier "achieves rapid early gains in execution success rate but provides limited improvement in visual quality" (§4.3). Exact per-iteration values exist only in Fig. 3, which was not reproduced in text. — [VCD](https://arxiv.org/html/2611.10840)
- **ManimTrainer, RITL-DOC @1 vs @3 (Table 3), Qwen 3 Coder 30B:**

  | Variant | VS @1 → @3 | RSR @1 → @3 |
  |---|---|---|
  | Base | 77.7 → 79.2 | 87 → 89 |
  | SFT | 80.8 → 82.6 | 89 → 92 |
  | GRPO | 83.0 → 85.7 | 92 → 94 |
  | GPT-4.1 (reference) | 81.9 → 82.8 | 92 → 94 |

  "the additional correction attempts consistently improved VS and RSR across all three training strategies, with greater gains seen with GRPO". With Base and SFT, extra loops "tend to lower the CodeBERTBLEU" (§4.3.2). The main experiments used "only one iteration" of RITL (§4.3.2). — [ManimTrainer](https://arxiv.org/html/2604.18364)
- **ManimCode budget and early stop.** The budget is 10 renders per input. Early stop: "Mean > 4.0 and every dimension > 3.5, confirmed by a second review on a shifted set of 8 frames" (Table 7). The RITL-DOC baseline as run by ManimCode "allows at most three feedback rounds and at most four renders" (C.1). — [ManimCode](https://arxiv.org/html/2611.08294)
- **ManimCode oscillation.** Two consecutive revisions oscillated (move down and clip, then move up and re-overlap), so the loop kept the first (§5.4, Fig. 6). — [ManimCode](https://arxiv.org/html/2611.08294)
- **StructCritic iteration limits.** "self-debugging and visual refinement each allow at most three iterations" (§3.1). — [StructCritic](https://arxiv.org/html/2611.38442)
- **Reels-RSI pass counts.** "The two reviewed reels needed 7 and 5 finalize passes … The headless reels needed 1–6 passes (median 2)" (§5.2). With accumulated lessons, reels needed 2.62 vs 3.21 passes (sign-flip p=0.069, n=24), but there was "no trend over the 24 reels" (Spearman ρ=+0.03) (§5.8). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **VibeVideoAgent version count.** GPT-6 Astra spread work over 7.0 versions per task with the highest resolution rate (Table 2 text). — [VibeVideo](https://arxiv.org/html/2611.34237)

### Inferences
- AniMind's 5-render budget is in the range these papers use. Its failure came from broken code, not too few rounds: two of five renders were spent on syntax errors.
- A syntax or AST check before rendering, plus a fallback to the best previous candidate, would recover those render slots.

### Gaps
- No paper reports a full per-round curve for visual-critique repair in Manim beyond @1 vs @3 (ManimTrainer, render errors only). VCD's per-iteration numbers are only in a figure.

---

## Q6. Should repair regenerate fresh or edit in place?

### Takeaway
Within a repair loop, editing in place with localized patches beats regenerating whole programs on both cost and quality, according to VCD and VibeVideoAgent. Best-of-N resampling gives little. ManimCode, however, starts each request fresh and keeps the best rendered candidate across revisions. The combination with the best support is: fresh first draft, in-place localized revisions, and best-candidate retention with rollback.

### Cited Findings
- **Best-of-N gives little (VCD Table 1).** Best-of-N barely beats vanilla: Qwen3-VL-8B L 66.2 → 66.9, GPT-4o L 81.6 → 82.7. Best-of-N "provides almost no visual improvement" for ChartMaster-7B (§4.3). Repeated sampling "repeatedly regenerate[s] the entire program, leading to substantial inference cost" (§1). — [VCD](https://arxiv.org/html/2611.10840)
- **Fresh draft, then revise in place (ManimCode).** "Each request starts from a newly generated program, and the loop retains the best successfully rendered candidate within a budget" (§4.2 Inference). — [ManimCode](https://arxiv.org/html/2611.08294)
- **Self-repair vs. resampling.** ManimCode's related work: "under matched sampling budgets such self-repair often gains little over resampling (Olausson et al., 2024)" (§2.1). This is ManimCode's summary of a 2024 paper, not a result of these papers. — [ManimCode](https://arxiv.org/html/2611.08294)
- **Whole-script rewrites lose detail (VibeVideo).** Rewrites "lose secondary static details" (Sonnet Argon L2 95.87% → 92.37%), while local diffs "leave working code alone" (§4.2). — [VibeVideo](https://arxiv.org/html/2611.34237)
- **Iterated regeneration drifts from the reference (ManimTrainer).** Extra RITL loops "encourage the model to add fixes to the initial code". The authors read the falling code-visual correlation under inference-time strategies as "the models attempting to fix broken code with innovative but sub-optimal methods" (§4.3.2, §4.4.1; Spearman ρ between VS and CBB: Vanilla 0.817, RITL 0.729, RITL-DOC 0.706, Table 5). — [ManimTrainer](https://arxiv.org/html/2604.18364)

### Inferences
- AniMind has a deterministic compiler, so "regenerate fresh" can mean recompiling from a corrected spec, which is cheap and keeps spec and code consistent, instead of resampling the LLM. This option sits outside what the papers tested.

### Gaps
- No matched-budget comparison of in-place edit vs. fresh resample exists for Manim visual critique.

---

## Q7. What do these papers say about fixer model size?

### Takeaway
Revision skill matters more than size:
- A 4B Manim fixer trained on repair trajectories beats untrained 27B and general-purpose MoE models.
- A trained 2B diagnostic verifier beats an untrained 32B one.
- A 7B model specialized for one-pass generation cannot use even gold feedback.

Below about 4B, RL-based training and documentation-heavy prompts help less, because long contexts saturate small models. ManimTrainer finds a 7–8B "sweet spot" for training gains. Weaker models also make the mistakes that deterministic rules catch, and they rewrite coarsely. No paper evaluates gpt-oss-20b.

### Cited Findings
**ManimCode**
- **Untrained models.** Single pass on ManimData-test / ManimBench RS: Qwen3.5-4B 7.0 / 31.0, Qwen3.5-9B 15.4 / 46.0, Qwen3.8-27B 39.8 / 59.0, GPT-4o 60.2 / 79.0. The untrained 4B in ManimCode's loop reaches 52.6 / 82.0. Trained 4B (SFT + RL, loop) reaches 96.6 / 97.0 (Table 2). — [ManimCode](https://arxiv.org/html/2611.08294)
- **Loops need strong models unless trained.** Existing agentic systems "typically rely on large models, often proprietary, and their refinement loops become much less reliable with smaller open alternatives" (§1). — [ManimCode](https://arxiv.org/html/2611.08294)
- **What each training stage buys.** "Trajectory supervision improves both render success and video quality, while RL primarily increases render success" (§5.2). — [ManimCode](https://arxiv.org/html/2611.08294)
- **Training mix.** The SFT mix had 14,587 execution-repair and 32,683 quality-revision examples (§4.1). — [ManimCode](https://arxiv.org/html/2611.08294)

**VCD**
- **Small trained verifier wins.** "a compact 2B model is sufficient to perform joint visual-code diagnostics" (§3.1.3). "both trained 2B-scale verifiers consistently achieve stronger refinement performance, showing that learned visual-code diagnostics are more effective than model scale alone" (§4.3). — [VCD](https://arxiv.org/html/2611.10840)
- **Revision ability is the bottleneck.** "the generator's ability to revise code is a key bottleneck. ChartMaster-7B is trained for direct generation but is not explicitly trained for instruction-following code revision" (§4.3). — [VCD](https://arxiv.org/html/2611.10840)

**ManimTrainer**
- **Size bands.** "SFT slightly outperforms GRPO for models with 4B parameters or fewer, whereas GRPO outperforms SFT for larger models" (§4.2). "Across families, the 7B-8B range emerges as an efficiency sweet spot" (§4.2). — [ManimTrainer](https://arxiv.org/html/2604.18364)
- **Documentation can overwhelm small models.** "For smaller models with less than 4B parameters, RITL occasionally outperformed RITL-DOC". A "likely explanation is context saturation since RITL-DOC can consume most of the available context length with dense API information overwhelming the smaller models" (§4.3, §4.3.1). — [ManimTrainer](https://arxiv.org/html/2604.18364)
- **GRPO models take feedback better.** GRPO models "are more receptive to iterative self-correction" (§4.3.1). — [ManimTrainer](https://arxiv.org/html/2604.18364)
- **Best results.** Qwen 3 Coder 30B (A3B, 3B active) with GRPO and RITL-DOC@3 reached 85.7% VS and 94% RSR (Table 3). — [ManimTrainer](https://arxiv.org/html/2604.18364)
- **Reported margin over GPT-4.1 is inconsistent.** The abstract says "+3 percentage points in VS". The conclusion says "+3.8 pp in VS and +2 pp in RSR", which matches GPT-4.1 RITL-DOC@1 (81.9 / 92). Against GPT-4.1 RITL-DOC@3 (82.8 / 94) the margin is +2.9 VS and 0 RSR. — [ManimTrainer](https://arxiv.org/html/2604.18364)

**VibeVideo and ReelsRSI**
- **VibeVideo.** Sonnet 5.5 (the smaller Claude) repaired "coarsely". Future work lists "guidance on edit locality for smaller coding models" (§4.2, §6). — [VibeVideo](https://arxiv.org/html/2611.34237)
- **ReelsRSI, weaker director.** With Claude Haiku directing and rules off: "30 violations — nine frames with Chinese text and no shipped font, fifteen unregistered timelines, six nondeterministic animations". With rules on: 18 firings and 5 violations left in one reel. The Sonnet director had 0 violations either way (§5.7, Table 8). — [ReelsRSI](https://arxiv.org/html/2610.14495)

**StructCritic**
- **Backbone-dependent gains.** Structured critique helped Gemini 3 Flash significantly (+8.41) but GPT-5.4-mini (+1.18) and Claude Haiku 4.5 (+0.62) were not statistically distinguishable from zero (Table 1, §5). — [StructCritic](https://arxiv.org/html/2611.38442)

### Inferences
- gpt-oss-20b is a general model, not trained on Manim repair. These results predict that its revision ability, rather than critique quality, will limit the loop, which is consistent with the syntax errors.
- Options the evidence supports:
  - narrow the Fixer's output space (patches, or spec edits validated against a schema);
  - add deterministic validation before render;
  - keep documentation context short;
  - fine-tune a fixer on logged repair trajectories, as ManimCode did.

### Gaps
- No paper tests gpt-oss-20b or any 20B dense or MoE model as a Manim fixer.
- No paper isolates fixer size while holding the critic fixed in a Manim loop.

---

## Q8. How do Reels-RSI-style systems turn recurring defects into permanent rules?

### Takeaway
Reels-RSI keeps four tiers of program-level memory:
- **L0**: logs every pass with a code snapshot.
- **L1**: pairs each fixed finding with the diff that fixed it and proposes scoped prose lessons.
- **L2**: compiles lessons that a static check can detect into `check(doc)` rules, each admitted only if it passes its own must-fail and must-pass examples.
- **L3**: lets an agent rewrite the playbook under a blind, held-out, position-robust pairwise gate it cannot edit.

"A model may propose, and only a check or a person may commit." Rules work as a retroactive audit: one rule found 4 latent defects in reels made before it existed. They also guard weak directors. Prose lessons cut review passes slightly but do not compound, and auto-accepted lessons pile up duplicates and contradictions.

### Cited Findings
**How the tiers are built (§4)**
- **L0.** "Each pass appends a record to .reels/runs.jsonl (findings with codes, lines and messages; frame count; duration) and snapshots the frame sources to .reels/history/NNN/" (§4.1). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **L1.** "for every fixed finding, the unified diff between the snapshot in which it was present and the one in which it was gone, labelled with what it fixed". A retrospective model "proposes at most five lessons, each with a kind (doc, rule, kit, taste), a scope … and an optional when condition such as preset=chalk". Lessons "land in an inbox, which is inert" until accepted. Then they are injected only into briefs "whose conditions the new reel satisfies" (§4.2). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **L2.** "A rule is a directory: rule.py exposing RULE (id, severity, lesson, fix) and check(doc) over a frame's text, plus bad.* files that must produce a finding and good.* files that must not … reels lessons accept --rule-dir refuses a rule lesson whose rule fails them. Rules run on every finalize and lint" (§4.3). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Severity.** "Severity error blocks render; warning is reported" (Appendix A). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Advice vs. enforcement.** "The line between L1 and L2 is the line between advice and enforcement … Only mistakes detectable from program text can become rules" (§4.3). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Example rule.** visible-from-state was learned in the study. It flags a GSAP fromTo that starts at opacity > 0, fades to 0, and lacks `immediateRender: false` (Listing 1). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **The 13 shipped rules.** They include timeline-registration, nondeterminism, cjk-font, caption-band, chained-no-position, polygon-winding and unpinned-cdn (Table 10). — [ReelsRSI](https://arxiv.org/html/2610.14495)

**L3 playbook evolution gate (§4.4)**
- **Procedure.** At most three edits to a copy of the skill. The candidate must win most blind votes on 4 training topics, "render at least as many reels, and lose no topic by more than ten composite points". It must then win at least half the votes on 4 held-out topics. "nothing changes until a person runs evolve apply" (§4.4). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **What the proposer can edit.** "The pipeline, the rules, the presets, the judge's rubric and the benchmark topics are out of its reach" (§4.4). — [ReelsRSI](https://arxiv.org/html/2610.14495)

**Results**
- **Retroactive audit.** The visible-from-state rule found "4" findings in 2 pre-existing reels (19 frames) and "0" in 21 later reels (117 frames) (Table 3). "Both pre-existing reels had been delivered and reviewed by a person, and nobody had noticed" (§5.4). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Rules rarely fire for a strong director.** "Across the 58 finalize passes of the 19 reels with logs, the thirteen rules fired only three times … while the renderer's own checks fired 184 times (30 errors, 154 warnings)". Over 92 reels and 260 passes, the rules fired 25 times, "18 of them in one weak-director reel" (§5.4). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Rule false positive.** The ablation's offline audit exposed one: polygon-winding. "It cost a two-line change to the rule's gate and a new must-pass example" (§5.7). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Lessons under human curation.** 56 proposed, 15 accepted, 1 rejected, 40 left in the inbox (§5.3). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Lessons do not compound (48-reel learning curve).** The store grew from 3 to 51 lessons. Passes were 2.62 vs 3.21 (p=0.069), but there was "no trend over the 24 reels". "four of them are narration-speed budgets that disagree with one another … several restate the same map-label rule … none was compiled into a check. Auto-acceptance grows a store; it does not grow a memory" (§5.8). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Lessons do not move the judge.** Judge score was 55.1 with lessons vs 55.6 without (p=0.53) (§5.8). In the 2×2 ablation, pairwise votes split 8–8 and 7–9 (pooled 15–17, p=0.86) (§5.7). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Rules on were judged slightly worse.** The rules-on vs rules-off twins split pooled 10–22 (p=0.05). The authors say this is "within what position alone produces" and that "no rule fired in any of these sixteen reels" (§5.7). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Evidence ranking after the false lesson.** The retrospective prompt "now ranks evidence (check findings and viewer words above judge notes)" (§5.3). — [ReelsRSI](https://arxiv.org/html/2610.14495)
- **Cost.** 105 headless reels cost $82.72 in metered agent time ($0.35–1.45 per 30-s reel) (§5.1). — [ReelsRSI](https://arxiv.org/html/2610.14495)

**Related practice in other papers**
- **ManimCode.** Its API knowledge base includes "the best-practice rules and example scenes of manim_skill" (2,219 cards) (§3.1). — [ManimCode](https://arxiv.org/html/2611.08294)
- **ManimAgent, as described by Reels-RSI.** ManimAgent (Jiang et al., 2026) "a Manim-writing agent with an episodic memory of success rationales and validated failure patterns … Its memory is prose retrieved into the prompt" (§6). This is a description from Reels-RSI's related work; ManimAgent itself was not read. — [ReelsRSI](https://arxiv.org/html/2610.14495)

### Inferences
- For AniMind, the analogue of an L2 rule is a check over the declarative spec or the compiled Manim code. Two AniMind defect types fit:
  - "fill specified but fill_opacity 0";
  - "arrow endpoints not bound to anchor objects".

  Each would carry must-fail and must-pass examples and run on every compile, and over past scenes for a retroactive audit.
- Defects detectable from the spec could be fixed once in the compiler. That is the "fixed in the tool rather than patched in the reel" path.
- Free-text VLM lessons should stay advisory (L1) and human-gated, given the false-lesson and contradiction findings.

### Gaps
- Only one lesson-to-rule conversion was exercised in Reels-RSI. Twelve of its 13 rules were ported from a predecessor checker (§7).
- No study measures rule-learning in a Manim or spec-compiler pipeline.
- The Reels-RSI GitHub repo was not read, so rule code beyond Listing 1 and Table 10 was not verified.
