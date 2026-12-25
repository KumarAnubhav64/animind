# AniMind major project research

22 December 2026

## Proposed project

**Verified layout repair for generated STEM explainer videos**

AniMind already turns an instructional prompt into an editable storyboard, a series of narrated Manim scenes, and a finished video. The research opportunity is to measure whether scoped repairs to the declarative scene can improve spatial quality while keeping the instructional content stable. A fine-tuned repair model is one treatment in that experiment. A deterministic heuristic and a small constraint-solving baseline establish when a model earns its inference cost.

**Research question.** On previously unseen STEM topic families, how often can a position-only scene repair eliminate blocking layout defects in one attempt while preserving the original lesson content and maintaining visual clarity?

**Secondary questions**

- Which defects are cheap mechanical fixes, which need relational layout, and which require replanning the scene because a required visual is missing?
- Does supervised fine-tuning improve verified repair over prompting the same base model with the same schema, evidence, and budget?
- How often does the geometry verifier agree with people? This is especially important for intentional overlap, crowded diagrams, and visual motion between rest states.

## Evidence from AniMind

The 32-minute capacitance run generated a 6-minute, 25-second video. Four of its five scenes took the free-drawing route. The saved node records show four free-layout repair visits and five free-vision rejects. Both the free-vision and kit-vision branches could publish with warnings. The four free-layout paths reached the layout retry cap. Across the recorded scene visits, free coding took 624 cumulative seconds, free vision review 561 seconds, and free spec repair 282 seconds. The visits overlap across scenes, so these sums describe stage workload. The word `ready` describes publication state, so treating it as an educational quality label would overestimate the baseline.

A historical review identified a different failure in the rolling-cylinder video. The visual reviewer complained about details in a planned force diagram and the repair replaced it with a diagram whose friction was wrong. The current workflow retains the preset diagram and records a warning. That case motivates independent semantic checks and preserving a valid candidate when evidence is weak. These two videos are diagnostic case studies. Their subject matter, routing, and production history differ, so their render times cannot isolate a kit effect.

The workspace contains 165 intermediate spec artifacts in 99 scene directories. This is a useful audit pool. A file is an attempt, and multiple attempts may target one scene. Neither an artifact's existence nor the scene's publication status qualifies it as a training label.

| Failure | Improvement with cross-topic value | Measure |
|---|---|---|
| Text overlaps a plot or is clipped | Move eligible objects with a verified patch. For densely coupled layouts, use measured bounds, anchors, and a reflow solver. | First verified repair, new collisions, text legibility |
| A tank fills late or an energy plot lacks shading | Use generic tracked quantities, clipped fills, and curve-region shading tied to narration cues. | Required visual event present at its cue |
| The critic asks the scene to show narrated-only details | Give each beat separately tagged visual and spoken requirements. Tie review questions to visual object IDs and cue spans. | False rejection and missed-visual rates against human labels |
| A repair changes the scientific meaning | Restrict spatial edits to position fields. Test semantic invariants and independently inspect the result for visual changes in meaning. | Preserved protected fields and same lesson content after rendering |
| Fallback and retries obscure cost | Record the selected provider and actual returned model per invocation along with route, retries, token usage when available, and stage duration. | Median and p90 latency, calls per usable scene, usage reporting coverage |
| The scene renders but the learner misses the principle | Add chapter navigation and one transfer question per lesson in the evaluation prototype. Rate the scene and the learner outcome independently. | Blind ratings and transfer-question accuracy |

## Related work and the contribution boundary

| Study | Relevant finding or approach | Implication for AniMind |
|---|---|---|
| [Code2Video, ICML 2026](https://proceedings.mlr.press/v306/chen26bx.html) | Planner, coder, and visual critic for educational video, with the MMMC benchmark and a model-based TeachQuiz. | Agent orchestration and generated Manim are established. Model quiz scores are an automation proxy for evaluating a video. |
| [SGA](https://arxiv.org/abs/2607.18116) | Partial execution recovers a symbolic scene graph and supports targeted spatial correction. Human preferences are also measured. | Geometry-aware correction is established. Include a deterministic comparator and blind preference judgments. |
| [EcoVid](https://arxiv.org/abs/2611.40472) | Geometry feedback, symbolic speech timing, and cache-aware context management evaluated across multiple renderers. | Measure the no-model repair path and sentence-aligned motion. Keeping latency and token figures separate makes the trade-off visible. |
| [OmniManim](https://arxiv.org/abs/2605.15585) | Learns keyframe layouts and uses object-, time-, and code-localized render feedback for repair, with edit cost and preservation objectives. | This is close prior art. Constrain AniMind's contribution to its declarative patch protocol and a controlled comparison on held-out educational scene families. |
| [ManimCode](https://arxiv.org/abs/2611.08294) | Fine-tunes a small shared model on Manim code, critiques, revisions, and render outcomes, followed by reviser reinforcement learning. | A generic fine-tuned Manim repair model is an established approach. AniMind's training targets can be compact verified data edits over typed scene state. |
| [ManimAgent](https://arxiv.org/abs/2606.30296) | Retrieves validated examples and recurring pitfalls from prior episodes. | Few-shot retrieval is a lower-cost learning baseline. Include it before attributing gains to weight updates. |
| [SimuScene](https://arxiv.org/abs/2602.10840) | Human-verified physics animation evaluation with scenario-specific requirements. | Use executable checks for quantities, directions, and state transitions when the scene representation supports them. |
| [Cavanagh and Kiersch](https://link.springer.com/article/10.1007/s11423-022-10181-1) | Applies multimedia learning principles through concise narrated segments and questions between segments. | Rate whether a visual arrives when needed and supports the intended idea. A learner study should measure transfer independently. |

The project can make three concrete contributions: a typed repair interface with an enforceable preservation boundary, an annotated dataset of failed and repaired STEM scenes, and a published comparison of repair methods under a held-out-topic protocol. The reviewed papers establish close precedents. A defensible claim is an experimentally measured benefit or limitation of this representation and evaluation design.

## Implemented experiment

The existing `SpecRepair` node now supports three layout strategies.

| Strategy | Behavior |
|---|---|
| `rewrite` | Whole-spec repair. For ordinary layout rewrites, the node now checks that the original title, text, equations, and plotted-data fields survive. Use the pre-change revision as the historical baseline. |
| `suggestions_first` | Tries positions suggested by the geometry checker, measures the candidate, and uses the existing rewrite path if the patch fails. |
| `patch_model` | Requests a small JSON patch from one dedicated OpenAI-compatible endpoint. An unverified patch follows the node's existing fallback edge. |

The patch changes only the `at` field of eligible, uniquely declared objects involved in a blocking overlap or out-of-frame defect. The allowed edits preserve formulas, label strings, beat order, and object IDs in the scene specification. AniMind recompiles and re-probes the result in the original compiler mode. The candidate needs a strictly smaller set of blocking defect identities and a lower layout score. Probe failures count against the candidate. This is a geometry check over sampled rest states. Compilers may reposition other rendered elements, intentional geometry can matter pedagogically, and movements between sampled states still need review.

The model endpoint is selectable without changing the planner, coder, or critic. In the backend settings, use `ANIMIND_LAYOUT_PATCH_MODEL`, `ANIMIND_LAYOUT_PATCH_BASE_URL`, and `ANIMIND_LAYOUT_PATCH_API_KEY` as needed. The endpoint must support Chat Completions with JSON mode. Select `patch_model` on a copy of Smart's `free_repair` node for a fresh run. Keep comparison workflows identical apart from the chosen repair strategy and model ID.

To run an offline replay against saved free-layout failures from the repository root:

```sh
PYTHONPATH=backend backend/.venv/bin/python backend/scripts/replay_layout_patches.py
```

Use `--project 001a7ad1730e` for the capacitance cases or `--strategy patch_model` to call the configured endpoint. The default replay reads SQLite in read-only mode, uses saved intermediate scene specs, and invokes the local Manim geometry probe. Run it against trusted artifacts generated by AniMind. It emits one JSON record per scene/run pair to standard output.

## Offline replay results

I ran the deterministic strategy against all 26 archived first-pass Smart free-layout failures that matched a saved free-coder run, spanning eight projects. The script applied one set of geometry suggestions per case and used the actual Manim dry-run probe to measure the candidate.

| Outcome | Scene runs |
|---|---:|
| Cleared every blocking geometry defect | 3 |
| Improved and accepted with blockers remaining | 5 |
| Candidate rejected by the geometry gate | 11 |
| No eligible position-edit target | 7 |
| Total | 26 |

The 19 probed candidates took a median of 13.2 seconds per case on this machine. Seven rejected candidates had fewer total blockers than before, but failed the stricter geometry rule. In the capacitance project, one of four free-drawing cases improved from 145 to 142 reported blockers, two candidates were rejected, and one case was ineligible. None cleared all blockers. Each reported defect is keyed by check, object IDs, and beat, so these counts can include multiple observations of a recurring visual problem across beats.

This is a retrospective local pilot. Some projects cover the same topic, and the stored evidence and scene files come from previous app runs. Use versioned input bundles, identical regenerated before/after probes, and an untouched topic split for a confirmatory experiment. These results justify keeping the patch modes opt-in and comparing the learned model with a stronger relational-layout baseline. A local Chat Completions smoke test verified the endpoint format. The pilot exercised Manim and the heuristic, with no trained-model or human-learning result.

## Held-out layout repair benchmark

The frozen corpus contains 89 measured scenes and yields 30 verified position-edit examples from the training families. The held-out set contains 18 authored perturbations, 17 archived Smart failures, and six clean controls. The geometry heuristic and untuned GPT-OSS 20B each received one repair attempt per blocked scene, scored by the same Manim probe and preservation checks.

| Held-out blocked scenes | Geometry heuristic fully repaired | GPT-OSS 20B fully repaired |
|---|---:|---:|
| Authored perturbations | 15 of 18 | 14 of 18 |
| Archived Smart failures | 3 of 17 | 2 of 17 |
| Total | 18 of 35 | 16 of 35 |

All six clean controls abstained. Every full model repair was also a full heuristic repair. The model partially improved four archived failures. The benchmark establishes an untuned comparison for this endpoint and prompt. The gap between authored and archived results supports collecting verified edits for more real layouts and evaluating a relational-layout comparator before training. [Benchmark protocol and reproduction commands](../docs/results/layout-repair-benchmark.md)

## Other fine-tuning points

| Node | Useful supervision | When it is worth training |
|---|---|---|
| `SpecRepair` | Defect report to verified patch or abstention | First experiment. Small outputs and direct automatic checks make the comparison feasible. |
| Free-form `SpecCoder` | Narration cues and visual intent to a validated structured spec | Next if the logs show defects cluster in first-pass scene planning. Add generic motion primitives and stabilize the spec before collecting many examples. |
| `Director` | Instructor-approved storyboards with explicit visual intent, visual beats, and narration cues | Pursue if blinded reviewers find that scenes omit the key idea even when their geometry is good. Annotation requires more instructor effort. |
| Vision critic | Render clips paired with human-labeled defect, affected object, and time interval | Pursue only if narrow structured QA and better frame sampling still show high false rejection. Geometry already supplies more precise signals for measurable layout defects. |
| Physics solver | Worked solutions with correctness checks and consistent conventions | Pursue for a dedicated exam-prep product. For the general explainer project, use verified variables, units, and equations so that a presentation change cannot silently alter an answer. |

The current scope prioritizes the repair experiment and cross-topic visual primitives. Building one hand-coded kit per chapter can be useful for product coverage, but would make it harder to tell whether the system generalizes. Stronger general models and retrieval remain comparison methods even if adapter training becomes unavailable.

## Dataset and model plan

1. **Freeze the scope.** Start with 30 held-out topics across mechanics, electromagnetism, calculus, linear algebra, probability, and algorithms. Include both concept explanations and worked problems. List the exact topics and required visuals before benchmark runs. Allocate families by split, for example by holding out all capacitors together rather than splitting their paraphrases or scenes.
2. **Annotate real defects.** Collect before specs, serialized geometry evidence, reference edits, and reference render clips where available. Label blocking versus cosmetic, intentional overlap, eligibility for position-only repair, and cases where the correct answer is to abstain. Attach provenance and deduplicate by scene and project. Train on the exact input and output contract used at inference.
3. **Create controlled perturbations.** Move existing objects in clean authored scenes to introduce collisions and clipping, then re-probe. Include conflicting moves, keyframes with intentional crossings, and clean examples that require abstention. Solved synthetic examples provide coverage for rare defects. Keep real held-out scenes as the primary test.
4. **Establish baselines before training.** Compare the verifier alone, direct geometric suggestions, a measured position solver, and the base model with the same JSON schema. If feasible, add a retrieval baseline with a small number of verified examples. Evaluate stopping after one repair and under a capped multi-attempt budget.
5. **Train a supervised LoRA adapter.** Start with a 3–4B open-weight instruction model whose license, context window, and serving support fit the experiment. A pilot of a few hundred verified examples can estimate whether to invest in a larger corpus. Keep synthetic examples, instructor corrections, and model-derived labels distinct in the data manifest. Choose checkpoint and hyperparameters on validation. Freeze the test set before looking at results. QLoRA can reduce training memory by freezing a quantized backbone and learning small adapter weights. [QLoRA](https://arxiv.org/abs/2305.14314)
6. **Compare and publish.** Change only the adapter between the base and tuned model arms. Release the cases you have rights to share, configuration, evaluator prompts, raw metrics, and examples where both approaches fail. Run a narrower human teaching study only after the scene-level measurement works.

## Evaluation and release milestones

**Primary endpoint.** First-attempt verified repair rate over paired eligible cases. Count a scene as fully repaired only when it has zero blocking defects and passes the preservation checks. Report partial improvement, abstention, and full-system usability separately. Include ineligible scenes in the end-to-end reporting denominator.

**Independent grading.** Two blinded raters review paired clips with audio and the intended visual requirements. Label factual correctness, legibility, intended contact, motion and narration alignment, and whether a visual made the concept easier to follow. Report agreement and adjudicate disagreements. Keep the production critic out of the human rubric. Any claim about learning requires learner data. Use pre/post questions and a novel transfer question where a study can be approved and run.

**Fair comparison.** Reuse the starting scene, evidence, compiler, checks, and call budgets. Record failure and abstention instead of dropping them. Report paired differences and confidence intervals clustered by topic. Publish geometry counts, median and p90 latency, retries, and tokens per usable scene. Report missing usage data separately. For end-to-end time comparisons pin the renderer, voice, quality settings and model providers.

**Milestones.** First reproduce the archived layout baseline and write a small adjudicated set. Then add the relational-layout comparator and one reusable visual primitive such as curve shading. Train only after baseline performance and annotation reliability are measured. Finish with an unseen-topic demonstration, a paired results table, a dataset card, and a failure analysis. A strong final demonstration is one worked problem and one concept scene used with the same compiler and validation tools, alongside a failure case the system correctly rejects.

**Operational follow-through.** Before enabling a new strategy by default, measure its effect on normal project latency and publication warnings. Surface verified, degraded, and unchecked states separately from successful video stitching. For public deployment, isolate generated Python render workers and restrict their filesystem and network access. Keep per-model endpoint credentials in backend settings and use a local replay when sensitive lesson inputs must stay on the machine.
