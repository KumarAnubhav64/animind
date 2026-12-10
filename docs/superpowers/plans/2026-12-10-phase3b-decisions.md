# Phase 3b implementation decisions

The approved design records D1–D21. This log records the choices made while implementing it.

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
