# Phase 3b implementation decisions

The approved design records D1–D21. This log records the choices made while implementing it.

Tasks 1–10 are implemented. Task 11 completed with a failed [live gate](../../results/phase3b-gate.md). The [boat replay](../../results/phase3b-boat-replay.md) isolates and retests the Kits scene workflow. The requested force and plot kits are implemented. The timeline kit and four-studio evaluation are pending.

| Task | Decision | Reason |
|---|---|---|
| 1 | Pin Tabler Icons 3.56.0 and keep all 41 planned concepts, with router as the canonical name for network. Use the upstream outline SVGs and license unmodified. | The release was available on npm. A local catalogue makes render inputs reproducible and keeps network access out of production. |
| 1 | Use upstream mail, device-laptop, home, building-factory-2, sailboat and settings for the project names envelope, laptop, house, factory, boat and gear. | Project names describe concepts shown to the model. The upstream names differ. |
| 1 | Discover canonical names from the vendored files. Match fallback keywords in reading order and prefer the longer alias at the same position. | This keeps the prompt catalogue aligned with available assets and picks the first narrated concept deterministically. |
| 2 | Validate slot objects with strict field names, preserve their original JSON, and normalize a bare `"all"` to `["all"]`. | The draft supports both reveal spellings. Normalizing keeps the structured-output schema simple while storing a single representation. |
| 2 | Separate structural slot validation from icon validation for compilation and geometry inspection. | A misspelt icon produces a repair hint, while its labelled tile and geometry remain available if compilation is invoked directly. |
| 3 | Use Manim's measured text bounds to wrap labels, including long tokens. Use wider compact tiles in vertical pipelines and switch half-width pipelines to the vertical layout. | Fitting five full-size vertical tiles made text too small in the probe. Compact rows protect legibility within the existing safe area. |
| 3 | Fit the complete kit once, then build a live tagged group as items appear. Install the kit helpers only when compiling a kit. | Partial reveals preserve positions and the probe sees only material that has appeared. Specs without kits generate the same prelude. |
| 3 | Treat a structurally valid kit as a complete visual, even at minimum slot count. Use a dark teal-blue default fill with white labels and neutral arrows. | The general compiler's three-object guard would otherwise reject a valid two-step process or one-line fallback. The dark fill stays readable against white graphics and text. |
| 4 | Keep the diagram centre tile dark teal. Alternate unspecified callout sides and route short lines across the gap to the nearest panel edge. | Stable side assignment leaves space for callout labels, even when several use the same side. |
| 4 | Use contrasting dark blue and plum headers for comparisons. Render the verdict beneath both columns when supplied. | Colour distinguishes the columns and the heading identifies each one independently of colour. |
| 4 | Keep the fallback kit out of the model's catalogue. Use a column of bullets and add a labelled icon tile only when the narration has a supported keyword. | The fallback always has narration text and adds a concrete visual when one is available. |
| 5 | Require probe coverage for a kit group when the first item appears, and for the newly revealed children on each reveal. Treat a kit as one protected repair ID. | Reveals can span beats. A kit-level guard preserves the diagram while allowing slot edits. |
| 5 | Put kit claims first in the two relevance slots and append exact field paths to the existing repair evidence. | This preserves the current check budget and points repairs to the relevant compact spec fields. |
| 6 | Require a visible label or contained text for filled shapes and assets at the end of each beat. Count a kit icon under its visibly labelled tile. | Checking completed beats permits staged reveals. An invisible label cannot satisfy the rule, and an icon does not need duplicate text. |
| 7 | Give Kits a dedicated system prompt with compact slot schemas, three complete examples and the existing v2 vocabulary. Use the existing structured call and validation retry loop. | The model chooses a kit in the same call. The prompt omits the older v2 examples to reserve Groq's request budget for the scene and its slot values. |
| 7 | Treat remaining validation issues and provider or compiler failures as an explicit failed branch in Kits. Keep the shared generator's raw-code fallback enabled for its existing callers. | Kits stays on the deterministic compilation path while other studios retain their existing routing. |
| 8 | Build the safe scene from narration clauses, falling back to visual intent and then the title for empty narration. Clear the previous best layout and video candidate when entering this route. | The fallback has usable text even with an empty storyboard field. Vision QA must not restore the rejected render from an earlier route. |
| 8 | Count uncertain relevance as a failure only with the Kits setting enabled. A safe candidate can be accepted with a vision warning, and its second fallback visit fails the scene. | This keeps the vision loop bounded and preserves the previous studios' uncertainty handling. |
| 5 | Require coverage of the newly revealed drawable parts. Keep the kit group in the relations map but skip its own coverage check. | The probe snapshots the end of `play` before the compiler wraps those same visible parts in their live group. Checking the wrapper would mark clean partial reveals as missing. |
| 9 | Route exhausted Kits layout checks to the safe scene. Preserve the existing render-spec repair and bounded vision review branches. | Sending exhausted layout candidates to render would allow unlabelled objects through. Safe scenes bypass the layout loop and can be probed independently by evaluation. |
| 9 | Skip kit actions in mathematical field patching. | The kit compiler owns diagram layout, so a conventional shape or equation fix must not rewrite a kit action. |
| 10 | Count distinct unlabelled IDs per scene and exclude that count from the historical geometric defect score. Infer labels and shapes for untagged top-level Manim objects in a separate probe field. | All studios can report unlabelled visuals without changing how earlier evaluation columns are calculated. Raw code with shapes inside groups has less reliable attribution. |
| 10 | Compute union coverage in each grid cell so nested labels and icons count once. Exclude title and group wrapper boxes, and calculate cosine similarity only on measured ready scenes. | The metric describes occupied canvas area and does not double-count a tile or compare missing measurements. |
| 10 | Record spec-coder fallback explicitly in node summaries, keeping earlier CSV columns intact. | An internal spec-to-raw fallback could previously bypass the standalone fallback node and go uncounted. |
| 11 | Run Kits and Quality v2 sequentially with the same topics, using a dedicated database and media directory. Leave the dev server running and verify status through `/api/projects`. | The plan's example runs endpoint is absent. Isolating storage keeps the evaluation from changing the user's projects or racing the server's run reconciliation. |
| 11 | Finish the scheduled baseline after Kits exceeded the fallback cap. Keep local Manim smoke frames alongside live artifacts and identify their origin in the report. | The baseline records what the provider could complete on the same settings. Diagnostic renders remain usable when a storyboard is blocked. |
| 11 | Apply the gate when the boat exceeds one fallback scene and fails to stitch. Leave Wave 2 and the full evaluation pending. | The approved gate requires both complete videos and limits safe fallback by topic. Additional kit types would not change these observed results. |
| 11 | Keep the raw CSVs, provider logs, database, and frames in the ignored evaluation media directory. Commit the aggregate findings and links. | The CSV error field can contain detailed provider metadata. Local artifacts preserve the evidence without adding provider diagnostics or generated media to Git. |

## Boat replay changes

| Decision | Reason |
|---|---|
| Make the Kits model return one kit name and its slot values. Build the region and staged reveals in the backend. | The original prompt exposed free-form geometry. Every blocking geometry defect in the two saved generated boat specs came from free-form objects. The normal Kits entry point now enforces the abstraction the test was intended to exercise. |
| Use Groq JSON mode for the small response and validate the result locally against the kit's existing slot model. Drop unknown optional icons while retaining their labels. | The provider rejected a full v2 spec in the original boat test. The compact response contains no action list, generated coordinates, or required icon vocabulary. Invalid diagram content gets bounded feedback and retry. |
| Keep compact repair on the same diagram-only contract. Allow a different public kit when the repair evidence calls for it. | A repair that needs to express a comparison can change the template without reconstructing the scene or adding free-form shapes. The internal safe kit is outside the model response contract. |
| Track render subprocess completion directly through non-blocking child polling and keep a file-backed log. | The original third scene wrote its MP4 but the event loop missed the exit. Direct polling reaps the child and preserves the existing timeout and cancellation behavior. |
| Replay the original three storyboard scenes. Reuse their available audio and use captions on the scenes that were muted in the original run. | This holds storyboard choices and voice inputs constant and avoids using Groq quota to regenerate unrelated planning or speech. Kit selection, layout checks, repair, rendering, and vision checks run through the production workflow. |

## Force and plot boat replay

| Decision | Reason |
|---|---|
| Add the two requested public kits to the existing compact slot path. Leave timeline for its own task. | The boat lesson needs a quantitative pressure trend and directed force vectors. The current storyboard has no time sequence that needs a timeline. |
| Draw one force per cardinal direction around a labelled body. Use a shared length scale for magnitude and place water or ground as contextual geometry. | Equal force magnitudes remain visually equal, including across different directions. A single vector per direction keeps anchors and labels distinct in the supported layout. |
| Use labelled numerical axes, up to two curves, and optional marked values. Sample a restricted arithmetic expression locally and check that sampled points and marks fit the chosen ranges. | The slope has a quantitative visual meaning. Invalid or unbounded expressions can be repaired before render, and model output never becomes arbitrary code in the scene. |
| Put curve names in a color-matched legend above the plotting area and place optional point labels beside their dots. | Legend text stays clear of endpoints and leaves room for numeric point labels. |
| Exempt specific intended geometry contacts, including a curve drawn over its axes and a force vector attached to its body. | The probe uses bounding boxes. The remaining unrelated elements still go through the usual overlap and label checks. |
| Prefer a plot for quantity-versus-quantity claims and a force diagram for direction or balance. For the water example use gauge pressure, about 9.8 kPa per metre of depth. | Pressure at the surface is zero relative to atmospheric pressure. This distinguishes the scientific trend from a list of depth labels. |
| Replay the same three boat scenes and original voice inputs with the existing Groq coder and vision settings, in fresh isolated storage. | The earlier boat replay supplies a like-for-like comparison of the new visual templates. |

## Binary search video

| Decision | Reason |
|---|---|
| Add a binary-search kit whose slots contain only a sorted array and target. Calculate every midpoint, comparison, and next range in the backend. | The pipeline kit lists steps but cannot depict the algorithm’s changing candidate set. Computing the trace also prevents the model from generating contradictory comparisons. |
| Keep columns aligned across successive rows. Use blue for active cells, amber for the current midpoint, green for a match, and muted gray for discarded cells. Include each candidate count and comparison in text. | Viewers can track exactly which cells were discarded and read the state without relying on color alone. |
| Use the same nine integers and target 23 from the worked explanation in a controlled one-scene test. Run the normal Kits scene workflow with live model selection, voiceover, layout, render, and vision. | Fixing the storyboard inputs verifies the intended 9 → 4 → 1 trace while exercising the production generation and rendering path. |

## Paced binary search video

| Decision | Reason |
|---|---|
| Give each search step four visual beats for the range, midpoint, comparison, and decision. Keep all three rows aligned and turn the match outline green only after the final decision. | The prior video revealed an entire decision at once. Separating the events gives each comparison time to register while keeping the original worked example. |
| Store guided pacing explicitly in new binary-search specs. Saved compact specs still render as before. Use compact pacing for a newly generated clip when its narration is shorter than the guided animation itself. | Original MP4s and specs remain reproducible. A short voiceover can still include the final search result instead of cutting it off. |
| Generate one spoken cue per visual beat for this export. Use each WAV segment’s measured duration to hold the frame and add a short pause before the next cue. | The animation advances after the spoken explanation, with extra time after a discard and the final match. The replay uses the saved numbers and target. |

## Paced boat replay

| Decision | Reason |
|---|---|
| Reuse the three accepted boat specs and add named pacing cues to the plot, force diagram, and comparison kits. | The prior replay already verified the three visual explanations. Reusing them makes it possible to isolate the pacing change. |
| Give the axes, curve, and each pressure marker separate cues. Reveal buoyancy and weight separately. Reveal each hull comparison column before the takeaway. | Each detail appears with the phrase that explains it. The curve has a longer draw time than a point marker, and the reveal stays on screen through the spoken cue. |
| Time this export from the measured WAV lengths and leave a short pause between cues and a longer hold at each scene end. Use local speech for the hull scene after the provider declined its audio requests. | The three videos can be stitched with narration in every scene. The last chapter uses a different voice because the Groq speech quota ran out. |

## Automatic pacing and scene count

| Decision | Reason |
|---|---|
| Prepare narration cues in the shared voiceover step. Measure the generated speech WAVs and assemble them with pauses before generation and rendering. | The timing is available to every studio, including during repair. A single-take retry estimates cue boundaries if segmented speech is unavailable. Muted output uses the same timeline for captions. |
| Persist beat endpoints in generated specs. Resolve explicit ordered cue mappings first and distribute beats across the narration timeline when a mapping is absent. | Layout checks, render retries, and saved-spec recompiles see the same beat times. Spec-based scenes hold deterministically, while direct-code scenes receive the numbered timeline as animation instructions. |
| Let the Director select the chapter count inside a configurable limit, eight by default. Give the limit to the Director and Producer and request revision before persisting an over-limit storyboard. | A focused explanation can use one scene and a more involved one can use several. The service no longer drops scenes from the end of an over-limit plan. |

Verification used measured PCM fixtures, a real Manim beat-timing probe, and a live one-scene Kits smoke test. Groq reached its speech quota in the live test, so it exercised the automatically timed caption path. The scene passed the layout and vision gates and completed without a safe-kit fallback. The older voiceover fixtures still verify the voiced timeline independently.

## Vector arrow test

| Decision | Reason |
|---|---|
| Add a coordinate-vector kit with two integer components. Draw the Manim arrow from the origin to the exact endpoint with no endpoint buffer. | A coordinate vector needs a reproducible start, direction, and endpoint. Generic positional arrows do not encode those relationships. |
| Use the same scale on both axes. Reveal the arrow, component triangle, and magnitude in separate beats. | Unequal axis scales distort the angle and the triangle. Separate reveals connect the signed components to the formula for length. |
| Treat the origin marker touching the arrow as intentional. Verify the rendered start and tip for a diagonal, a negative horizontal component, and a vertical downward vector. | The origin marker belongs on the arrow's tail. Endpoint checks catch a reversed or displaced arrow even when its bounding box looks plausible. |
| Replay the first accepted render as one 27-second example, with four timed captions and local speech. | The full run repeated the diagram in four chapters, and Groq exhausted its speech quota. The replay keeps one diagram on screen as each cue adds to it. |

Four real Manim probes checked both arrow endpoints and equal axis scaling, including a shallow diagonal and a straight-down vector. The focused test suite passed 13 tests. The live Director chose four scenes and all passed layout. The last scene retained a vision warning after repair because the narration promised specific colors the kit had not been asked to draw. The math evaluator also logged unrecognized kit operations. The replay uses four cues that describe the accepted diagram and decodes with both audio and video.

- [Paced vector example](../../../backend/media/vector-explainer/vector-paced.mp4)
- [Research method, implementation decisions, and paired fault test](../../results/phase3b-vector-verification.md)
