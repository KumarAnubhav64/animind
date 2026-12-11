# Phase 3b boat replay

The same three storyboard scenes from the original [Wave 1 gate](phase3b-gate.md) were replayed in an isolated project. Groq generated each diagram from the saved narration and visual brief. The original audio was reused for the pressure scene and the other two retained captions. The replay used the normal layout, repair, render, vision, and stitch workflow.

## Result

| Check | Original boat run | Boat replay |
|---|---:|---:|
| Rendered scenes | 2/3 | 3/3 |
| Scenes routed to the safe kit | 3 | 0 |
| Initial generated candidates that passed the layout gate | 0/2 | 3/3 |
| Raw-code fallbacks | 0 | 0 |
| Unlabelled objects in rendered scenes | 0 | 0 |
| Blocking geometry defects in rendered scenes | 0 | 0 |
| Stitched video | No | Yes |

The original prompt let the model add free-form shapes and coordinates. Those objects caused the blocking geometry defects in both generated scenes. The original run also hit a structured JSON rejection and missed a Manim exit notification. Kits now generates and repairs one compact kit at a time, validates its slots locally, and builds the layout and reveals in code. The renderer directly reaps its Manim child.

## What the frames show

- **Pressure grows with depth.** A labelled diagram shows three depth labels. Their callouts do not encode increasing pressure. The vision check flagged this after two attempts. The workflow accepted the scene with its warning.
- **Buoyant force from displaced water.** A comparison shows a floating object and a sinking block, with force balance explained in text.
- **Density, shape, and Archimedes’ principle.** The two columns distinguish how much water each hull displaces. Both use the same boat icon, so the hull shapes themselves are conveyed only by the labels.

The replay supports the kit approach for reliable placement and rendering. This template set communicates the boat lesson’s comparisons through readable text and icons, and the frames still lack a visual encoding of pressure magnitude or hull geometry. The original two-topic comparative gate remains open after this boat-only replay.

## Artifacts

- [Boat video, 83 seconds](../../backend/media/phase3b-boat-replay/media/8b59e3644b4a/final_video.mp4)
- [Contact sheet](../../backend/media/phase3b-boat-replay/contact-sheet.jpg)
- [Scene metrics](../../backend/media/phase3b-boat-replay/eval.csv)

## Verification

514 backend tests passed. [Implementation decisions](../superpowers/plans/2026-12-10-phase3b-decisions.md)
