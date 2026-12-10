# Binary search video test

The controlled storyboard searched for 23 in `[3, 7, 11, 15, 19, 23, 27, 31, 35]`. The normal Kits scene workflow generated its compact spec with the existing Groq model. The binary-search kit calculated the trace and rendered successive aligned rows.

| Active candidates | Midpoint | Result |
|---:|---:|---|
| 9 | 19 | Too small. Keep the four candidates to the right. |
| 4 | 27 | Too large. Keep the one candidate to the left. |
| 1 | 23 | Found. |

Amber marks the midpoint, gray marks excluded values, and green marks the match. The probe tests assert that array columns stay aligned across the rows, the correct cells change color, and the labels pass the layout gate.

The 18.56-second narrated video passed layout and vision review with zero fallbacks, unlabelled objects, or blocking geometry defects. The non-render suite passed 510 tests. Both focused Manim probe tests also passed.

- [Video](../../backend/media/phase3b-binary-search/media/b7267cade8d6/final_video.mp4)
- [Contact sheet](../../backend/media/phase3b-binary-search/contact-sheet.jpg)
- [Trace](../../backend/media/phase3b-binary-search/trace.json)
- [Evaluation metrics](../../backend/media/phase3b-binary-search/eval.csv)

## Paced replay

The revised narrated export runs 56.15 seconds. It uses the same values and target. Each search step has separate reveals for the active row, midpoint, comparison, and decision. The spoken lines start after their corresponding reveals, with longer pauses after discarding values and after the match.

| Time | Search range |
|---:|---|
| 0:02 | Nine values, then check 19 and keep the four on the right |
| 0:21 | Four values, then check 27 and keep the one on the left |
| 0:40 | One value, then check 23 and reveal the match |

Ten narration cues were newly synthesized. Groq's daily speech quota interrupted the final two, so they were taken from the original recording with the same voice.

The export decodes fully with picture and audio. All 12 cue frames were inspected, and the geometry probe found no blocking defects. It reported advisory clearance warnings around the compact status lines. The 30 targeted non-render tests and the guided layout probe passed.

- [Paced video](../../backend/media/phase3b-binary-search-paced/binary-search-paced.mp4)
- [One frame per beat](../../backend/media/phase3b-binary-search-paced/beat-sheet.jpg)
- [Cue timings](../../backend/media/phase3b-binary-search-paced/timing.json)
