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
