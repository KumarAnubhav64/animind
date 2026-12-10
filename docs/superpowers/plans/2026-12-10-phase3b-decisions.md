# Phase 3b implementation decisions

The approved design records D1–D21. This log records the choices made while implementing it.

| Task | Decision | Reason |
|---|---|---|
| 1 | Pin Tabler Icons 3.56.0 and keep all 41 planned concepts, with router as the canonical name for network. Use the upstream outline SVGs and license unmodified. | The release was available on npm. A local catalogue makes render inputs reproducible and keeps network access out of production. |
| 1 | Use upstream mail, device-laptop, home, building-factory-2, sailboat and settings for the project names envelope, laptop, house, factory, boat and gear. | Project names describe concepts shown to the model. The upstream names differ. |
| 1 | Discover canonical names from the vendored files. Match fallback keywords in reading order and prefer the longer alias at the same position. | This keeps the prompt catalogue aligned with available assets and picks the first narrated concept deterministically. |
| 2 | Validate slot objects with strict field names, preserve their original JSON, and normalize a bare `"all"` to `["all"]`. | The draft supports both reveal spellings. Normalizing keeps the structured-output schema simple while storing a single representation. |
| 2 | Separate structural slot validation from icon validation for compilation and geometry inspection. | A misspelt icon produces a repair hint, while its labelled tile and geometry remain available if compilation is invoked directly. |
