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
