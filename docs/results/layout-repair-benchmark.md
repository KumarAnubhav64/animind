# Smart workflow and layout repair benchmark

## Workflow fix

When the layout retry budget ran out, Smart restored the best scene spec and recompiled it as v2. Free drawing starts in v1, so the selected candidate could render differently from the scene that had passed through the probe. The workflow now uses the original code and geometry artifact from the selected candidate. An unchanged repair can reuse that measurement, and a failed probe cannot displace a measured candidate.

A compiler-only comparison on archived capacitance specs found fewer blocking observations with v2 in the three scenes both compilers could probe.

| Capacitance scene | v1 blockers | v2 blockers |
| --- | ---: | ---: |
| Charge per volt | 313 | 155 |
| Doubling charge and voltage | 434 | 241 |
| Dielectric | 145 | 72 |

The fourth free-drawing scene failed both probes. The three compared scenes still had substantial blockers in v2. The experiment compiled the same archived specs and measured geometry. An end-to-end test with v2-generated specs and visual review would be needed to evaluate a routing change.

The patch model stays an opt-in comparison. These workflow fixes apply independently of the model choice.

## Corpus

The authored lessons use a title, a concept label, an equation, and a takeaway. Each has a clean control and three deliberate faults: overlap, out of frame, and a combination of both. The builder measures the clean and damaged scenes with Manim. It accepts a reference patch only when it can reconstruct the probe-verified clean spec exactly and the geometry gate accepts the difference.

The archive set uses first-pass free-drawing failures from prior Smart runs. The builder reads the database in read-only mode and remeasures the reconstructed v1 scene. These cases have measured evidence and no reference patch. They test transfer to real model-generated layouts. Known topic families shared by the synthetic and historical cases are assigned to test together. Historical cases without an assigned family are skipped.

| Artifact | Content |
| --- | --- |
| `cases.jsonl` | Frozen scene specs, measured evidence, split assignment, and eligible object IDs |
| `train.jsonl` | Chat-format supervised examples from the training families, with verified position edits |
| `references.jsonl` | Reference edits for authored cases, with their split for auditing |
| `manifest.json` | Split counts, training count, family assignments, and skipped probe errors |
| `baseline.jsonl` | Recorded predictions and outcomes from the deterministic geometry suggestion baseline |

The case file leaves out the reference patches. Give a trainer only `train.jsonl`. Keep validation for model decisions and reserve test results for the final comparison. Clean controls check that the repair gate abstains on clean geometry. They are excluded from the training output because the production position model is called only when at least one eligible object exists.

This first corpus covers position and overlap defects in short, deliberately simple scenes. It needs denser and independently annotated repairs before it can support a broad training claim. The verifier scores geometry at Manim rest states. Timing, visual pedagogy, and scientific interpretation need independent review.

The local build produced **89 cases**. There are 40 training-family cases, eight validation cases, and 41 held-out test cases (24 authored and 17 archived). The chat export contains **30 verified position-edit examples**. Seven archived cases did not complete geometry verification. Two additional archived runs belonged to an unassigned topic family and were outside this build.

## Held-out geometry baseline

| Held-out cases | Blocking at input | Fully repaired | Partial improvement | Rejected |
| --- | ---: | ---: | ---: | ---: |
| Authored perturbations | 18 | 15 | 0 | 3 |
| Archived Smart failures | 17 | 3 | 5 | 9 |

All six held-out clean controls abstained. A full repair cleared every blocker while satisfying the position-only schema and the geometry gate. The large gap between authored perturbations and archived failures is the main finding for training. Keep the archived subset visible and add verified candidate patches from real scenes before using aggregate synthetic performance to decide whether a tuned model helps.

## Commands

From the repository root:

```sh
PYTHONPATH=backend backend/.venv/bin/python backend/scripts/layout_benchmark.py build \
  --out backend/media/layout-benchmark

PYTHONPATH=backend backend/.venv/bin/python backend/scripts/layout_benchmark.py evaluate \
  --cases backend/media/layout-benchmark/cases.jsonl --split test --jobs 3 \
  > backend/media/layout-benchmark/baseline.jsonl
```

Use `build --synthetic-only` on a checkout without the historical database and media. To compare a base model and a future adapter, use `evaluate --strategy patch_model` against the same case file and switch only the configured `ANIMIND_LAYOUT_PATCH_MODEL` and endpoint as needed. The evaluator sends only the scene and defect prompt to that endpoint. It reruns the same geometry checks on the returned patch and writes the aggregate to stderr.


## Base model protocol

The first direct model arm uses Groq's `openai/gpt-oss-20b` without an AniMind adapter. The run uses temperature 0, low reasoning effort, 1,024 completion tokens, and the same case file, compiler modes, position schema, and geometry acceptance rule as the heuristic. It sends at most 18 distinct blocking conflicts that involve an editable object, keeping the first occurrence of each check and object combination. The verifier receives the full original evidence. The cap is fixed across cases in this arm because some archived prompts otherwise exceed the provider's per-minute token limit by themselves.

The direct endpoint returned JSON validation errors on dense cases in preflight with the default reasoning setting. The scored run uses low reasoning uniformly. Requests were paced and transient API errors could be retried by the client. Each case was scored on one returned patch and its geometry probe. Model identity and reported usage are recorded per successfully returned response. The six clean controls require no model call.

The run can be repeated with the patch endpoint and API key configured in the backend environment:

```sh
ANIMIND_LAYOUT_PATCH_MODEL=openai/gpt-oss-20b \
ANIMIND_LAYOUT_PATCH_BASE_URL=https://api.groq.com/openai/v1 \
ANIMIND_LAYOUT_PATCH_REASONING_EFFORT=low \
PYTHONPATH=backend backend/.venv/bin/python backend/scripts/layout_benchmark.py evaluate \
  --cases backend/media/layout-benchmark/cases.jsonl --split test --strategy patch_model \
  --max-evidence 18 --jobs 4 --request-interval 7 --request-retries 3
```

## Base model results

| Held-out blocked cases | Geometry heuristic fully repaired | GPT-OSS 20B fully repaired |
| --- | ---: | ---: |
| Authored perturbations | 15 of 18 | 14 of 18 |
| Archived Smart failures | 3 of 17 | 2 of 17 |
| Total | 18 of 35 | 16 of 35 |

The model fully repaired a subset of the heuristic's successes. The heuristic alone fully repaired one additional authored case and one additional archived case. The model produced four partial repairs, ten geometry rejections, and five invalid patches overall. All six clean controls skipped the model.

The initial pass reached the provider token limit on five archived cases. Each yielded a model response when retried at a slower cadence with the same input and generation settings. These responses replace only the rate-limit errors in the final comparison. The provider reported GPT-OSS 20B for all 35 scored responses and reported 55,013 input tokens and 4,426 output tokens. These totals cover returned responses.

On this benchmark, the direct model arm fell short of the heuristic, including on archived scenes. This establishes the untuned comparison point for a future adapter. The result measures geometry under the fixed input cap and one returned patch per case.

To reproduce the paired analysis from the local run artifacts:

```sh
PYTHONPATH=backend backend/.venv/bin/python backend/scripts/layout_benchmark.py compare \
  --baseline backend/media/layout-benchmark/baseline.jsonl \
  --candidate backend/media/layout-benchmark/base-gpt-oss-20b-final.jsonl
```
