# Boat replay with force and plot kits

This replay reused the three original boat scenes, the available original voiceover, and captions for the other scenes. It used the same Groq and vision settings as the [compact-Kits boat replay](phase3b-boat-replay.md). Groq chose the kit and slot values for each scene through the normal Kits workflow.

| Scene | Kit | What the visuals show |
|---|---|---|
| Pressure grows with depth | Plot | A rising straight line for pressure relative to the surface. The marked values are 9.8 kPa at 1 m, 29.4 kPa at 3 m, and 49 kPa at 5 m. |
| Buoyant force from displaced water | Force diagram | Equal-length arrows show upward buoyant force and downward weight on a floating boat. |
| Density, shape, and Archimedes’ principle | Comparison | Side-by-side outcomes show the relationship between displaced water, force balance, and floating. |

All three scenes rendered and stitched into an 82.8-second video. The recorded checks found zero fallbacks, unlabelled objects, blocking layout defects, or vision failures. All 533 backend tests passed.

The pressure scene passed its vision relevance check on the first render. The preceding replay's callout diagram still carried a relevance warning after repair. The new plot makes the change with depth visible on quantitative axes.

## Artifacts

- [Boat video](../../backend/media/phase3b-boat-force-plot/media/eadc46ae4325/final_video.mp4)
- [Pressure frames](../../backend/media/phase3b-boat-force-plot/media/eadc46ae4325/scenes/6a671adb0b9e/runs/vision_checks-1-frames/contact_sheet.jpg)
- [Force diagram frames](../../backend/media/phase3b-boat-force-plot/media/eadc46ae4325/scenes/986931e011d1/runs/vision_checks-1-frames/contact_sheet.jpg)
- [Full contact sheet](../../backend/media/phase3b-boat-force-plot/contact-sheet.jpg)
- [Scene metrics](../../backend/media/phase3b-boat-force-plot/eval.csv)

## Paced replay

The paced replay reused the three accepted visual specs and authored one narration cue per reveal. Each cue begins after its visual transition. Its measured audio length sets the hold, with a short pause between cues and a longer pause at scene endings. The final video is 1 minute 51 seconds.

| Starts at | Scene | Beats |
|---:|---|---:|
| 0:00 | Pressure grows with depth | 5 |
| 0:47 | Buoyant force from displaced water | 3 |
| 1:19 | Density, shape, and Archimedes' principle | 3 |

The first two chapters use Groq narration. The final comparison uses local narration after Groq's speech quota was reached. All three rendered scenes passed the blocking geometry checks, and the stitched video decodes fully. The targeted kit suite passed 44 tests.

In normal production the Writer supplies the teaching ideas and target duration. The Director is prompted to group them into three or four scenes, the Producer reviews the storyboard, and the service applies the workflow's scene cap. This storyboard grouped four ideas into three chapters. Plot, force diagram, and comparison beats are timed within those chapters. Typical generated drafts use each kit's preferred animation and reading times and shorten the holds to fit the narration budget. This replay used measured audio for each cue.

- [Paced boat video](../../backend/media/phase3b-boat-paced/boat-paced.mp4)
- [One frame per beat](../../backend/media/phase3b-boat-paced/beat-sheet.jpg)
- [Cue timings](../../backend/media/phase3b-boat-paced/timing.json)
