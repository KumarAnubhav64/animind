# Measuring coordinate-vector correctness in AniMind

## Research basis

EcoVid uses deterministic measurements of Manim scenes for layout feedback and binds animation timing to measured speech intervals. AniMind already uses both ideas. We extended the existing geometry probe to measure whether a mathematical diagram satisfies the coordinate relation it is meant to teach. [EcoVid, November 2026](https://arxiv.org/abs/2611.40472)

PhysVideo measures whether a generated video meets quantitative targets and compares the result with its simulation. We adapted the idea of an executable check to coordinate vectors. In AniMind, the reference is the pair of signed components in the scene spec and the measurement comes from Manim objects at the end of a beat. [Simulate, Render, Measure, December 2026](https://arxiv.org/abs/2612.03471)

## Method

For a specification with components `(x, y)`, obtain the actual scene positions `O`, `X`, and `Y` corresponding to coordinates `(0, 0)`, `(1, 0)`, and `(0, 1)`. Compute the target position as `O + x(X − O) + y(Y − O)`. Inspect the visible Manim arrow's actual start and tip. Both endpoints must be within 0.0001 scene units of their reference positions. The two axis unit lengths must agree to the same absolute tolerance.

| Decision | Reason |
|---|---|
| Measure geometry in the existing Manim dry run. | Reuses the scene execution already paid for by the layout check and adds zero model calls. |
| Read the expected components from the spec and measure the arrow and axes independently. | Comparing only the arrow's rectangle loses direction. Deriving the expected endpoints from the measured axes keeps the test valid if the whole diagram moves or scales. |
| Check the last geometry sample in each beat where the arrow is visible. | A reveal can have intermediate geometry. End-of-beat checks verify the result once the animation settles. |
| Report a blocking `vector_geometry` defect with the arrow and axes IDs. | The production layout gate can route a failing candidate through its existing bounded repair path. The current best-candidate policy can still deliver a warning after that budget is exhausted. |
| Run both versions of the checker on identical probe outputs. | Isolates the effect of the vector measurements from generation variance, narration choices, and provider limits. |
| Keep the geometric and audiovisual claims separate. | A successful endpoint check establishes the drawn coordinates at sampled rest states. Caption alignment, sentence meaning, and the independent appearance of the final encoded frames need separate checks. |

## Controlled pilot

The test compiles a fixed `(3, 4)` vector and changes one property at a time before the Manim dry run. The comparison arm uses the same layout checker, including coverage and overlap checks, with the coordinate-vector relation disabled. Clean inputs cover `(3, 4)`, `(−3, 4)`, `(0, −4)`, and `(12, 1)`. These are engineered regression fixtures. They do not estimate the frequency of these faults in generated videos.

| Introduced fault | Original gate | Gate with vector measurement |
|---|---|---|
| Reversed tail and tip | Passed | Blocked |
| Arrow buffer moved both endpoints | Passed | Blocked |
| X-axis units shortened by 10% | Passed | Blocked |

All four clean examples passed the extended gate. The first accepted scene from the live run also passed a fresh dry run with the extended gate. The test suite covering the vector kit, spec coder, layout checks, and Manim probe passed 38 tests. A further 45 workflow tests passed.

Reproduce from `backend/` with `uv run pytest -q tests/test_vector_kit.py`.

## Evaluation for the paper

1. Freeze the topic list and per-scene expected observations before comparing outputs. Use the 10 existing topics as a pilot and add held-out examples with signed, axis-aligned, and shallow vectors. Compare the same candidates with the geometry relation enabled and disabled. Report fault detection, clean-case rejection, and dry-run latency. Sample the final MP4 independently to check tip visibility, endpoint appearance, and preservation through encoding.
2. Evaluate end-to-end generation separately. Hold the model, input storyboard, speech provider, and repair budget fixed for the technique ablation. Compare scene render rate, geometry defects, visual claim coverage, repair visits, fallback rate, and narration alignment. Log whether timing comes from measured speech or estimated captions.
3. Ask two reviewers to label shuffled scenes and adjudicate disagreements. Add two or three concept questions per topic to measure what viewers can recover from the video, using explicit answer keys. Report viewer comprehension separately from model and layout scores. [Code2Video and TeachQuiz](https://arxiv.org/abs/2510.01174)

## Follow-up from the live vector run

The Director chose four chapters. All four passed the original layout gate, but the last scene retained a vision warning after a repair. The narration named colors the vector kit had not been asked to draw, and repair replaced the triangle with a callout diagram. Every initial scene spec also rebuilt the whole vector example. Next, bind each narration cue to a specific reveal, choose shared visual attributes before writing narration, and reject repairs that remove checked diagram relationships. The pilot tests coordinate correctness directly. It provides no comparative result for those follow-up changes.

- [Paced one-diagram replay](../../backend/media/vector-explainer/vector-paced.mp4) with local Flite narration and four timed captions.
- [Full studio run](../../backend/media/vector-explainer/media/3e7057694ed2/final_video.mp4) with timed captions after the Groq speech quota was reached.

## Kokoro narration replay

The replay uses the INT8 Kokoro v1.0 ONNX model and the `af_heart` English voice. The runtime, model, and voice pack live in `~/.local/share/animind/kokoro`, isolated from the backend's Python environment. We kept the same four visual beats and paced the new render from the actual 24 kHz WAV lengths. Each cue starts 0.2 seconds after its reveal, with at least 0.85 seconds before the next beat and 2.5 seconds after the final cue.

The Ryzen 5 5600H generated 14.6 seconds of speech in 7.8 seconds including model load. Peak process memory was about 305 MiB. The resulting 26.2-second video passed the geometry check and decoded with both audio and video. The replay measures CPU narration feasibility for this example. A comparison of voice quality would require a separate listening test.

- [Kokoro vector replay](../../backend/media/vector-explainer/vector-kokoro.mp4)
- [Measured timing](../../backend/media/vector-explainer/kokoro/timing.json)
- [Kokoro model files](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0)
