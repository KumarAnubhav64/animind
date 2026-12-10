# Phase 3a live acceptance

The local `Quality v2` project “Why does a boat float on water” (`d7a917d323c8`) produced a final MP4. The video endpoint returned HTTP 206 with an MP4 header, and the project page showed the final video, all three scenes, and the recorded render takes.

| Scene | Render takes | Delivered | Spec used | Vision checks |
| --- | ---: | --- | --- | --- |
| Pressure and Displacement | 2 | Yes | Raw-code fallback | Skipped |
| Average Density and the Hull | 1 | Yes | Raw-code fallback | Skipped |
| Shape Beats Material | 2 | Yes | Raw-code fallback | Skipped |

The layout checker reported zero blocking defects on all three bypassed checks and wrote no probe artifacts. The configured coding service rejected or returned underspecified specs. The configured vision router returned HTTP 503 and its fallback returned HTTP 404. This run verifies the fallback production path and edit-suite UI. A measured v2 layout and the three-studio evaluation are still pending.

A second project with the same topic, workflow and model configuration (`757e1e203130`) reached production. Its outcome was pending at handoff.
