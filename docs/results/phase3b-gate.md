# Phase 3b Wave 1 live gate

**Verdict: fail.** The Kits boat run reached the safe fallback on three scenes. D21 allows one per topic and requires a complete video for both topics. Wave 2 and the four-studio evaluation stop at this gate.

## Conditions

The evaluation CLI ran Kits followed by Quality v2 with the same two topics and beginner audience. Both used the existing Groq settings and the approved `qwen/qwen3.8-27b` vision fallback. The evaluation used an isolated SQLite database and media directory under `backend/media/phase3b-gate`. The development API reported no active productions when the comparison started.

## Results

| Studio | Topic | Ready scenes | Scenes routed to safe kit | Unlabelled objects in ready scenes | Blocking geometry defects in ready scenes | Full video |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Kits | Boat | 2/3 | 3 | 0 | 0 | No |
| Kits | Binary search | No storyboard | — | — | — | No |
| Quality v2 | Boat | No storyboard | — | — | — | No |
| Quality v2 | Binary search | 0/4 | — | — | — | No |

Kits used zero raw-code fallbacks. Both CLIs finished and wrote their CSVs. Quality v2 produced no ready scenes, so the relative defect-rate requirement could not be measured.

## What happened

- Kits generated three boat scenes. Two compiled specs exhausted layout repairs. The first used free-form shapes alone. The third included a labelled diagram, but its blocking overlap, coverage, and out-of-frame defects came from the added free-form objects. Groq rejected the other scene’s structured spec. All three selected the deterministic safe kit.
- Two boat scenes rendered and each measured zero unlabelled objects and zero blocking geometry defects. The third Manim process wrote its MP4 but did not report its exit to the renderer. The bounded timeout marked the scene as failed, so the project could not stitch a video.
- Groq's daily token limit blocked the Kits binary-search storyboard and the Quality v2 boat storyboard. Quality v2 drafted four binary-search scenes, then its first scene hit the same token limit and production stopped.
- The [Kits CSV](../../backend/media/phase3b-gate/eval-kits-gate.csv) and [Quality v2 CSV](../../backend/media/phase3b-gate/eval-qv2-gate.csv) are local artifacts. The logs and isolated database are in the same directory.

## Frames

- [Boat, live Kits run](../../backend/media/phase3b-gate/kits-boat-contact-sheet.jpg) shows the two finished scenes, four chronological frames per scene.
- [Binary search, local smoke render](../../backend/media/phase3b-gate/smoke/binary-search/contact-sheet.jpg) shows the hand-authored four-step pipeline example.
- [Boat, local smoke render](../../backend/media/phase3b-gate/smoke/boat/contact-sheet.jpg) shows the staged callouts from the labelled-diagram prompt example.

## Verification

The full backend suite passed, with 509 tests. The normal Manim renderer also produced complete MP4s for the local binary-search pipeline, labelled boat diagram and safe-kit examples.
