# Phase 3b Diagram Kits Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add diagram kits (a `use_kit` spec op), a vendored icon library, mandatory labels, a deterministic safe-kit fallback and a new "Kits" studio, then evaluate it against the three existing studios.

**Architecture:** The LLM writes a SceneSpecV2 that may contain a `use_kit` action with named slots. `SpecCompilerV2.op_use_kit` emits Manim code that builds the kit with runtime-measured layout (`arrange`/`next_to`) and tags every part with a deterministic child ID. A pure `kit_outline()` gives the layout checks, checklist and spec repair the kit's child IDs and internal relations without coordinates. The Kits studio is Quality v2 with `spec_coder_kits` in place of `spec_coder_v2`, and a `safe_kit` node in place of the raw-code fallback and fixer.

**Tech Stack:** Python 3.13, Pydantic v2, Manim CE, LangGraph workflow nodes, pytest (`-m render` for Manim-invoking tests), Groq gpt-oss-120b.

**Spec:** `docs/superpowers/specs/2026-12-10-phase3b-diagram-kits-design.md` (decisions D1–D21). Read it before starting any task.

## Global Constraints

- Run everything from `backend/`. Tests: `uv run pytest -q` (all 467 existing tests must still pass); Manim tests: `uv run pytest -q -m render <file>`.
- Quality v2, Default and Direct code must behave exactly as today. New behaviour sits behind kit ops (absent from their specs) or node params that default off.
- Kit child IDs: `<kit_id>.<slot><n>` for items (1-based), `<item_id>.label`, `<item_id>.icon`, `<kit_id>.e<n>` for connectors. Kit IDs may not contain `.`.
- Label limits: kit item labels 1–28 characters and at most 4 words. Notes and points at most 60 characters. `key_points` lines at most 60 characters.
- Thresholds stay unchanged: clearance 0.2, safe area x ∈ [-6.75, 6.75], y ∈ [-2.5, 2.2], font ≥ 20, contrast ≥ 2.5:1.
- Kit text uses `font_size=26` for labels and `22` for notes, never below 20.
- Icons: Tabler Icons (MIT), outline style, vendored under `backend/assets/icons/` with `LICENSE-tabler.txt`. No network access at runtime.
- An unknown icon name is a validation issue. After validation it compiles to a labelled tile with no icon. It never becomes a bare circle.
- Kits studio only: no raw LLM Manim code, and gpt-oss-20b never edits code.
- The backend dev server runs `uvicorn --reload`. Do not start live runs while editing `app/`. Live evals use the CLI with `ANIMIND_VISION_MODEL_FALLBACK=qwen/qwen3.8-27b`.
- Commit after every task. Messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A kit with the maximum slot count and long labels** (pipeline with 5 steps of 28 characters) must stay inside the safe area with no overlaps. Owned by Task 3 (`test_pipeline_max_slots_fits_safe_area`, render).
2. **A spec mixing a kit with free objects that reference kit children** (`label` targeting `k1.step2`, `connect` from `k1.step3`) must validate, compile and probe cleanly. Owned by Task 5 (`test_free_label_targets_kit_child`).
3. **The LLM emits `reveal` for item IDs that don't exist, or reveals before `use_kit`.** This must be a validation issue, not a crash or a silent no-op. Owned by Task 2 (`test_reveal_unknown_items_is_issue`).
4. **Spec repair drops one pipeline step** (5 → 4). It must be accepted, while dropping the whole kit must be rejected. Owned by Task 5 (`test_repair_may_shrink_kit_but_not_drop_it`).
5. **Narration with no sentence punctuation, or an empty narration, reaching the safe kit.** It must still produce a valid spec with at least one line and render. Owned by Task 8 (`test_safe_kit_handles_unpunctuated_and_empty_narration`).

---

### Task 1: Icon library

**Files:**
- Create: `backend/assets/icons/*.svg` (about 40), `backend/assets/icons/LICENSE-tabler.txt`, `backend/app/pipeline/icons.py`, `backend/scripts/vendor_icons.py`
- Test: `backend/tests/test_icons.py`

**Interfaces:**
- Produces:
  - `ICONS_DIR: Path`
  - `ICON_NAMES: tuple[str, ...]` (sorted canonical names)
  - `resolve_icon(name: str | None) -> str | None`: canonical name, or `None` for empty or unknown. Case- and space-insensitive, synonym-aware.
  - `icon_path(name: str) -> Path | None`
  - `match_icon(text: str) -> str | None`: first canonical icon whose name or synonym appears as a whole word in `text`, for the safe kit.

- [ ] **Step 1: Write `scripts/vendor_icons.py`.** It downloads `@tabler/icons` from npm and copies the chosen outline SVGs plus the licence. Pin the version: get the current one with `npm view @tabler/icons version` and hard-code it. The script maps canonical name → Tabler file name; the canonical list is the D8 list. Run it once with `uv run python scripts/vendor_icons.py` and commit the SVGs, not a download step.
- [ ] **Step 2: Write the failing tests**

```python
def test_every_registered_icon_has_a_file():
    assert len(ICON_NAMES) >= 35
    for name in ICON_NAMES:
        assert icon_path(name).is_file()

def test_resolve_synonyms_and_case():
    assert resolve_icon("Letter") == "envelope"
    assert resolve_icon(" mail ") == "envelope"
    assert resolve_icon("spaceship") is None
    assert resolve_icon(None) is None

def test_match_icon_whole_word():
    assert match_icon("How does email reach a mail server") in {"envelope", "server"}
    assert match_icon("photosynthesis in a leaf") == "leaf"
    assert match_icon("abstract algebra") is None

def test_licence_vendored():
    assert (ICONS_DIR / "LICENSE-tabler.txt").read_text().startswith("MIT")

@pytest.mark.render
def test_icon_svg_loads_in_manim():
    from manim import SVGMobject
    m = SVGMobject(str(icon_path("envelope")))
    assert m.width > 0
```

- [ ] **Step 3: Run the tests and confirm they fail.** `uv run pytest -q tests/test_icons.py` → ImportError.
- [ ] **Step 4: Implement `app/pipeline/icons.py`.** It holds a `_SYNONYMS: dict[str, tuple[str, ...]]` table, with at least the mail, letter and email synonyms for envelope.
- [ ] **Step 5: Run the tests and confirm they pass, including `-m render`.**
- [ ] **Step 6: Commit.** `feat(kits): vendor Tabler icon library with synonym registry`

---

### Task 2: Kit framework, slot models, schema and validation

**Files:**
- Create: `backend/app/pipeline/kits/__init__.py`, `backend/app/pipeline/kits/base.py`, `backend/app/pipeline/kits/registry.py`
- Modify: `backend/app/schemas/spec.py` (`SpecActionV2`, `_V2_OPS`, `SceneSpecV2.validate_ids`, `_extra_defined_ids`)
- Test: `backend/tests/test_kits_schema.py`

**Interfaces:**
- Consumes: `resolve_icon` (Task 1).
- Produces:
  - `SpecActionV2` new optional fields: `kit: str | None`, `slots: dict[str, Any] | None`, `items: list[str] | None`, `role: str | None` (only `"decor"` is meaningful).
  - Ops `use_kit` and `reveal` are added to `_V2_OPS`.
  - In `kits/base.py`:
    - `KitLabel = Annotated[str, ...]`: stripped, 1–28 characters, at most 4 words.
    - `KitNote`: at most 60 characters.
    - `IconName`: `str | None`.
    - `@dataclass ChildSpec(id: str, kind: str, slot_path: str)`, where kind ∈ {`kit_tile`, `label`, `asset`, `connector`, `text`, `shape`, `axes`}.
    - `@dataclass KitOutline(children: list[ChildSpec], label_target: dict[str, str], connector_ends: dict[str, tuple[str, str]], items: list[str], item_children: dict[str, list[str]], checks: list[tuple[str, list[str]]])`.
    - `class Kit(ABC)` with `name: str`, `use_when: str`, `hidden: bool = False`, `Slots: type[BaseModel]`, `outline(kit_id: str, slots: BaseModel) -> KitOutline`, and `emit(kit_id: str, slots: BaseModel, region: str, out: KitEmitter) -> None` (Task 3).
  - In `kits/registry.py`:
    - `register_kit(kit: Kit) -> Kit`
    - `get_kit(name: str) -> Kit | None`
    - `visible_kits() -> list[Kit]`
    - `parse_slots(action: SpecActionV2) -> tuple[Kit, BaseModel] | list[str]`: issues on failure.
    - `kit_outline(action: SpecActionV2) -> KitOutline | None`
    - `icon_issues(slots: BaseModel) -> list[str]`: unknown icon names in any `icon` field.
- Validation rules added to `SceneSpecV2.validate_ids`:
  - `use_kit` needs an `id` without `.`, a known `kit`, and slots that parse.
  - An unknown icon is an issue that lists close names.
  - `reveal` needs `target` to be a kit defined earlier, and every `items` entry must be in that kit's `outline.items` or be `"all"`.
  - `use_kit` defines its kit ID and every child ID, so later `label`/`connect`/`animate` may target children.
- Task 2 registers one test-only kit inside the test file. Real kits come in Tasks 3–4.

- [ ] **Step 1: Write the failing tests** (using a `_DummyKit` registered in the test with Slots `{steps: list[{label: KitLabel, icon: IconName}] 2..5}`)

```python
def test_use_kit_valid_spec_has_no_issues(): ...  # assert spec.validate_ids() == []
def test_unknown_kit_is_issue(): ...              # "unknown kit 'flowchart'" in issues; lists available kits
def test_label_too_long_or_too_many_words():      # 29 chars -> issue; "a b c d e" -> issue
def test_slot_count_bounds(): ...                 # 1 step and 6 steps -> issues naming min 2 / max 5
def test_unknown_icon_is_issue_with_suggestions(): ...  # icon "mailbx" -> issue mentioning "mailbox"
def test_kit_id_with_dot_is_issue(): ...
def test_reveal_unknown_items_is_issue(): ...     # Review Focus 3: reveal before use_kit, and unknown item id
def test_children_are_defined_ids(): ...          # later label target "k1.step2.label"'s parent "k1.step2" passes
def test_existing_v2_specs_unchanged(): ...       # the two SPEC_CODER_V2_EXAMPLES "good" specs still validate clean
```

- [ ] **Step 2: Run them and confirm they fail.** `uv run pytest -q tests/test_kits_schema.py`
- [ ] **Step 3: Implement the base module, the registry and the schema changes.** Close-name suggestions use `difflib.get_close_matches(name, ICON_NAMES, n=3)`.
- [ ] **Step 4: Run the new tests and the full suite; both pass.** `uv run pytest -q`
- [ ] **Step 5: Commit.** `feat(kits): kit framework, slot validation and use_kit/reveal ops`

---

### Task 3: Compiler support and the `pipeline` kit

**Files:**
- Create: `backend/app/pipeline/kits/emitter.py`, `backend/app/pipeline/kits/pipeline.py`
- Modify: `backend/app/pipeline/spec_compiler_v2.py` (`_op_table`, `_prelude`, new `op_use_kit`, `op_reveal`)
- Test: `backend/tests/test_kits_compile.py`

**Interfaces:**
- Consumes: Task 2 `Kit`, `kit_outline`, `parse_slots`; Task 1 `icon_path`.
- Produces:
  - `KIT_HELPERS_SOURCE: str`: Manim helpers added to the prelude **only when the spec contains a `use_kit`**. Quality v2 output stays byte-identical, and a test asserts this.
    - `_kit_tile(label: str, icon: str | None, color, width=2.2, height=1.5) -> VGroup`: a RoundedRectangle (corner 0.2, fill opacity 0.85), the icon recoloured with `set_fill(opacity=0).set_stroke(WHITE, 3)` and scaled to height 0.6, and a label `Text(font_size=26)`. Internal elements are positioned with `arrange(DOWN, buff=0.15)` and the label is fitted to the tile width minus 0.3.
    - `_kit_fit(group, region)`: scales the group down only, to the region box (full 12.8×4.2 centred at (0, −0.15); left/right 6.0×4.2 centred at (±3.3, −0.15)), then moves it to the centre.
  - `class KitEmitter` (in `emitter.py`) wraps the compiler: `line(code: str)`, `tag(var: str, child_id: str, kind: str)`, `var(child_id) -> str`. Kits emit construction code only. `op_use_kit` handles fitting and animation.
  - `op_use_kit(a)`:
    1. Parse the slots.
    2. `kit.emit(...)` builds every mobject and a top-level `VGroup` named after the kit ID.
    3. `_kit_fit(group, region)`.
    4. Register the kit ID and every child ID in `known`/`boxes`/`regions`.
    5. Count `visual_count += len(outline.items)`.
    6. Reveal `a.items` (default all) in outline order, each item's children with `FadeIn` + connectors with `Create`, 0.8 s per item.
  - `op_reveal(a)` reveals not-yet-shown items of `a.target`. A child is added to the scene only when revealed, so the probe sees unrevealed items as absent. That is fine because the coverage check uses `beat_adds` from Task 5, which lists only revealed items per beat.
  - Kit `pipeline`:
    - Slots: `steps: list[{label: KitLabel, icon: IconName = None, note: KitNote | None = None}]` with 2–5 items, `direction: Literal["right","down"] = "right"`.
    - Layout: tiles `arrange(RIGHT|DOWN, buff=0.9)`. A note is a `Text(font_size=22)` `next_to(tile, DOWN, buff=0.15)` for right, and `RIGHT` for down.
    - Connectors `k.e<n>` use the existing always_redraw `Arrow` between consecutive tiles, using the tiles' facing edges.
    - Items are `step1..stepN`. The checklist line is `"The diagram shows the steps <label1> → <label2> → … in order."`
    - `use_when`: "a process or flow with ordered steps".

- [ ] **Step 1: Write the failing tests**

```python
def test_quality_v2_code_unchanged_without_kits():  # compile both SPEC_CODER_V2_EXAMPLES; assert "_kit_tile" not in code
def test_pipeline_emits_tagged_children():          # "k1.step1", "k1.step1.label", "k1.e1" all appear in _tag(...) lines
def test_pipeline_reveal_items_subset_then_rest():  # use_kit items=["step1"] then reveal items=["step2","step3"]; FadeIn order matches
def test_unknown_icon_compiles_to_tile_without_icon():  # bypass validation; code has _kit_tile("…", None, …)

@pytest.mark.render
def test_pipeline_probe_has_no_blocking_defects(tmp_path):  # 3 steps with icons; check_layout(...) has no blocking defects
@pytest.mark.render
def test_pipeline_max_slots_fits_safe_area(tmp_path):   # Review Focus 1: 5 steps x 28-char labels, both directions
```

`check_layout` relations for the render tests come from `relations_from_spec`. Until Task 5 they use a local helper built from `kit_outline`.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement the emitter, the helpers, the compiler ops and the `pipeline` kit.**
- [ ] **Step 4: Run them, including `-m render`, plus the full suite; all pass.**
- [ ] **Step 5: Commit.** `feat(kits): compile use_kit/reveal and add pipeline kit`

---

### Task 4: `labelled_diagram`, `comparison` and hidden `key_points` kits

**Files:**
- Create: `backend/app/pipeline/kits/labelled_diagram.py`, `backend/app/pipeline/kits/comparison.py`, `backend/app/pipeline/kits/key_points.py`
- Test: `backend/tests/test_kits_wave1.py`

**Interfaces:**
- Consumes: Task 3 `KitEmitter`, `_kit_tile`.
- Produces:
  - **`labelled_diagram`**
    - Slots: `center: {label: KitLabel, icon: IconName = None}`, `parts: list[{label: KitLabel, side: Literal["left","right","top","bottom"] | None = None}]` with 2–6 items.
    - Layout: a larger centre tile (3.0×2.2). Callout labels are placed on the requested sides, or alternate left/right when no side is given, at most 3 per side, stacked with `arrange(DOWN, buff=0.35)` and `next_to(center, side, buff=1.2)`. Each callout has a `Line` connector from the label to the centre tile's nearest edge.
    - Items: `center`, `part1..N`. Checklist: `"<center> is shown with labelled parts: <p1>, <p2>, …"`. `use_when`: "one main object with named parts".
  - **`comparison`**
    - Slots: `left`, `right`: `{title: KitLabel, icon: IconName = None, points: list[KitNote]}` with 1–3 points each, plus `verdict: KitNote | None`.
    - Layout: two columns centred at x = ±3.2, each a tile plus a points `VGroup` `arrange(DOWN, aligned_edge=LEFT, buff=0.2)`, with a vertical divider `Line` marked `role` decor. The verdict is a text line under both columns.
    - Items: `left`, `right`, `verdict`. Checklist: `"<left.title> and <right.title> are compared side by side."` `use_when`: "two things side by side".
  - **`key_points`** (`hidden = True`, never shown to the LLM)
    - Slots: `heading: KitNote`, `lines: list[KitNote]` with 1–3 items, `icon: IconName = None`.
    - Layout: an optional icon tile on the left; lines as `Text(font_size=28)` bullets `arrange(DOWN, aligned_edge=LEFT, buff=0.35)`.
    - Items: `line1..N`. Checklist: one check per line, `"The frame shows: <line>"`.

- [ ] **Step 1: Write the failing tests.** For each kit: a golden test asserting the tagged child IDs, a min- and max-slot `@pytest.mark.render` probe test with no blocking defects, and slot validation bounds. `key_points` must not appear in `visible_kits()`.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement the three kits.**
- [ ] **Step 4: Run them, including `-m render`, plus the full suite; all pass.**
- [ ] **Step 5: Commit.** `feat(kits): labelled_diagram, comparison and key_points kits`

---

### Task 5: Make the layout checks, checklist and spec repair kit-aware

**Files:**
- Modify: `backend/app/pipeline/layout_checks.py` (`relations_from_spec`), `backend/app/pipeline/checklist.py` (`_action_check` / `build_checklist`), `backend/app/workflow/nodes/spec_repair.py` (`_object_ids`), `backend/app/prompts/spec_repair.py` (`spec_repair_user_prompt`, system prompt text)
- Test: `backend/tests/test_kits_consumers.py`

**Interfaces:**
- Consumes: `kit_outline` (Task 2).
- Produces:
  - `relations_from_spec`:
    - For `use_kit`, merge `outline.label_target` and `outline.connector_ends`.
    - Record `group_children[kit_id] = [all child ids]` and `group_children[item_id] = item_children[item_id]`.
    - `beat_adds` gets the kit ID plus the children of revealed items only (`a.items` or all). `reveal` adds the children of its items.
    - New `Relations.decor: set[str]` collects IDs from actions with `role == "decor"` and kit children of kind decor.
  - `build_checklist`: for `use_kit`, emit `outline.checks` as `kind="relevance"` items, ahead of other spec items. They state the narration's content, so D14's "uncertain counts as fail" applies to them. They count toward the existing relevance reservation.
  - `top_level_ids(spec: SceneSpecV2) -> set[str]` in `layout_checks.py`: `beat_adds` minus every kit child ID. `spec_repair._object_ids` uses it (D18).
  - `kit_slot_path(spec: SceneSpecV2, child_id: str) -> str | None` in `kits/registry.py`, e.g. `"kit k1, steps[1].label"`. `spec_repair_user_prompt` appends it to each defect line that names a kit child. The system prompt gains one rule: "To fix a defect on a kit part, edit that kit's slots; you may add or remove slot items but not the kit."

- [ ] **Step 1: Write the failing tests**

```python
def test_relations_exempt_kit_internal_pairs(): ...   # label/tile and arrow/tile pairs are in _exempt_pairs
def test_beat_adds_follow_reveal(): ...               # items=["step1"] in beat 0, reveal step2 in beat 1
def test_checklist_includes_kit_checks_first(): ...
def test_free_label_targets_kit_child(): ...           # Review Focus 2: validates, compiles, relations map label -> k1.step2
def test_repair_may_shrink_kit_but_not_drop_it(): ...  # Review Focus 4: stub structured_call; 5->4 steps accepted; kit removed -> "repair rejected"
def test_repair_prompt_shows_slot_path(): ...          # defect on "k1.step2.label" -> prompt contains "steps[1].label"
```

- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement the changes.**
- [ ] **Step 4: Run the new tests and the full suite (the existing layout/checklist/repair tests must not change); all pass.**
- [ ] **Step 5: Commit.** `feat(kits): kit-aware relations, checklist and spec repair`

---

### Task 6: `unlabelled_object` check

**Files:**
- Modify: `backend/app/pipeline/layout_checks.py` (`Defect.check` literal, `check_layout` signature), `backend/app/workflow/nodes/layout_check.py` (new param)
- Test: `backend/tests/test_layout_checks.py`, `backend/tests/test_layout_check_node.py`

**Interfaces:**
- Produces:
  - `check_layout(probe: ProbeResult, relations: Relations, check_unlabelled: bool = False) -> list[Defect]`.
  - When enabled, every visible object at a beat's last snapshot with kind in {`shape`, `asset`, `kit_tile`} gets a blocking `unlabelled_object` defect, unless one of these holds:
    - it is a `label_target` value;
    - it is in `relations.decor`;
    - a visible text-kind object's centre lies inside its box;
    - it is a member of a group whose label targets the group.
  - `LayoutCheckNode` param: `ParamSpec(name="check_unlabelled", type="bool", default=False, label="Require labels")`, passed through to `check_layout`.

- [ ] **Step 1: Write the failing tests**

```python
def test_unlabelled_off_by_default(): ...           # filled shape with no label -> no unlabelled_object
def test_unlabelled_shape_blocks_when_enabled(): ...
def test_label_target_inside_text_and_decor_are_exempt(): ...  # must-pass cases, one assertion each
def test_layout_check_node_passes_param(): ...      # stub probe; params {"check_unlabelled": True} -> defect present
```

- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement the check and the param.**
- [ ] **Step 4: Run the tests and the full suite; all pass.**
- [ ] **Step 5: Commit.** `feat(kits): optional unlabelled_object layout defect`

---

### Task 7: Kits SpecCoder (prompt, no raw fallback, node)

**Files:**
- Create: `backend/app/prompts/spec_coder_kits.py`, `backend/app/workflow/nodes/spec_coder_kits.py`
- Modify: `backend/app/agents/scene_graph.py` (`generate_spec_with`)
- Test: `backend/tests/test_spec_coder_kits.py`

**Interfaces:**
- Consumes: `visible_kits()`, `ICON_NAMES`.
- Produces:
  - `generate_spec_with(state, schema, system_prompt, mode, prompt_key: str | None = None, agent_label: str | None = None, allow_raw_fallback: bool = True)`.
    - When `allow_raw_fallback` is False, either of these returns `{"spec_failed": True, "spec_json": None, "code": None, "fell_back": False, "spec_error": "<reason>"}` without calling `generate_code`: any exception, or spec issues remaining after the retries.
    - Defaults keep today's behaviour exactly.
  - `SPEC_CODER_KITS_SYSTEM_PROMPT: str`, built at import time from:
    - a kit table (name | use when | slots with limits), generated from `visible_kits()` and each `Slots.model_json_schema()`;
    - the icon list (`ICON_NAMES`);
    - the rules: prefer a kit when one fits; every kit item needs a short label (≤ 4 words) taken from the narration's own terms; use `reveal` to show items as the narration mentions them; free objects need a `label` or `role: "decor"`;
    - the v2 vocabulary prompt;
    - one GOOD example each for `pipeline` (mail delivery) and `labelled_diagram` (boat hull).
  - `SpecCoderKitsNode(SpecCoderV2Node)`: `type = "spec_coder_kits"`, `label = "Spec Coder (Kits)"`, `branches = ("next", "failed")`, params `(MODEL_PARAM("coder_model"), PROMPT_PARAM("spec_coder_kits"))`. `run` calls `generate_spec_with(..., prompt_key="spec_coder_kits", agent_label="SpecCoder Kits", allow_raw_fallback=False)`. `choose_branch` returns `"failed"` if `merged.get("spec_failed")`.
  - Register `spec_coder_kits` as a prompt key wherever `PROMPT_PARAM` keys are enumerated (check `app/workflow/overrides.py` / `_scene_common.py`).

- [ ] **Step 1: Write the failing tests**

```python
def test_prompt_lists_visible_kits_and_icons(): ...  # "pipeline" in prompt; "key_points" not in prompt; "envelope" in prompt
def test_prompt_examples_validate(): ...             # both GOOD examples parse as SceneSpecV2 with no issues and compile
def test_no_raw_fallback_on_exception(monkeypatch): ...  # structured_call raises -> spec_failed True; generate_code never called
def test_no_raw_fallback_on_persistent_issues(monkeypatch): ...
def test_default_still_falls_back(monkeypatch): ...  # allow_raw_fallback default -> generate_code called (unchanged)
def test_node_branches(): ...                        # choose_branch -> "failed" / "next"
```

- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement the prompt, the parameter and the node.**
- [ ] **Step 4: Run the tests and the full suite; all pass.**
- [ ] **Step 5: Commit.** `feat(kits): kits spec coder without raw-code fallback`

---

### Task 8: Safe-kit fallback node, and safe-kit/uncertain handling in vision checks and repair

**Files:**
- Create: `backend/app/pipeline/safe_kit.py`, `backend/app/workflow/nodes/safe_kit.py`
- Modify: `backend/app/workflow/nodes/vision_checks.py`, `backend/app/workflow/nodes/spec_repair.py`
- Test: `backend/tests/test_safe_kit.py`, `backend/tests/test_vision_checks.py`

**Interfaces:**
- Consumes: `key_points` kit (Task 4), `match_icon` (Task 1).
- Produces:
  - `build_safe_kit_spec(title: str, narration: str, visual_description: str) -> SceneSpecV2`:
    - `set_title`;
    - one `use_kit` `key_points` with heading = title clipped to 60 characters;
    - lines = the first 3 narration sentences, each cut at the first clause boundary (`,;:—`) and then hard-clipped at a word boundary to ≤ 60 characters;
    - if the narration has no usable sentence: the visual description, else the title;
    - icon = `match_icon(title + " " + narration)`;
    - a closing `wait`.
    - Always validates with no issues.
  - `SafeKitNode`: `type = "safe_kit"`, `label = "Safe Kit"`, `branches = ("next", "failed")`.
    - First visit: returns `{"spec_json", "code" (compile_spec v2), "spec_path": True, "spec_mode": "v2", "safe_kit": True, "fell_back": True, "layout_defects": [], "qa_failures": []}`.
    - If `state.get("safe_kit")` is already true, it returns `{}` and branches `"failed"`.
  - `SpecRepairNode.run`: if `state.get("safe_kit")`, return `{"spec_path": False, "detail": "safe kit is not repaired"}` first.
  - `VisionChecksNode`:
    - New param `ParamSpec(name="relevance_uncertain_fails", type="bool", default=False, label="Unsure relevance fails")`. When it is true, results with verdict `uncertain` on items of `kind == "relevance"` count as failures.
    - When `state.get("safe_kit")`, `choose_branch` never returns `"fail"`; it returns `"gave_up"` instead (the scene is accepted with its warning).

- [ ] **Step 1: Write the failing tests**

```python
def test_safe_kit_spec_validates_and_compiles(): ...
def test_safe_kit_lines_clipped_and_icon_matched(): ...   # long sentence -> <= 60 chars; "mail" topic -> icon "envelope"
def test_safe_kit_handles_unpunctuated_and_empty_narration(): ...  # Review Focus 5: >= 1 line both cases
def test_safe_kit_node_second_visit_fails(): ...
def test_spec_repair_refuses_safe_kit(): ...
def test_vision_uncertain_relevance_fails_only_when_enabled(): ...  # stub check_items
def test_vision_safe_kit_never_routes_to_fail(): ...

@pytest.mark.render
def test_safe_kit_renders_cleanly(tmp_path): ...   # probe: no blocking defects
```

- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement the builder, the node and the two node changes.**
- [ ] **Step 4: Run the tests, including `-m render`, plus the full suite; all pass.**
- [ ] **Step 5: Commit.** `feat(kits): deterministic safe-kit fallback`

---

### Task 9: The Kits studio

**Files:**
- Create: `backend/app/workflow/builtin/kits.json`
- Test: `backend/tests/test_builtin_workflows.py` (add cases next to the Quality v2 ones, reusing `_stub_scene_io` / `_compile_and_run`)

**Interfaces:**
- `kits.json` starts as a copy of `quality_v2.json` with name `"Kits"`, description "Diagram kits and icons; no raw-code fallback", and these changes:
  - nodes: `spec_coder_v2` → `spec_coder_kits`; `fallback_coder` and `fixer` removed; `safe_kit` added; `layout_check.params = {"check_unlabelled": true}`; `vision_checks.params = {"relevance_uncertain_fails": true}`.
  - edges:

    | From | To |
    |---|---|
    | `voiceover.next` | `spec_coder_kits` |
    | `spec_coder_kits.next` | `math_check` |
    | `spec_coder_kits.failed` | `safe_kit` |
    | `spec_repair.fallback` | `safe_kit` |
    | `safe_kit.next` | `render` |
    | `safe_kit.failed` | `fail_scene` |
    | `render.error` | `safe_kit` |

  - All other Quality v2 edges stay.
- Check that `math_check` passes `use_kit` actions through unchanged. If `apply_fixes` drops or rewrites them, make it skip `use_kit`/`reveal` actions and add a test for that.

- [ ] **Step 1: Write the failing tests**

```python
def test_kits_validates(): ...                      # validate_workflow(...) == []
def test_kits_happy_route(...): ...                 # ... spec_coder_kits next -> math_check -> layout_check ok -> render ok -> accept
def test_kits_spec_failure_routes_to_safe_kit(...): ...   # spec_failed -> safe_kit next -> render ok -> vision -> accept
def test_kits_render_error_twice_fails_scene(...): ...    # render error -> safe_kit -> render error -> safe_kit failed -> fail_scene
def test_sync_inserts_kits_builtin(...): ...        # extend the existing sync test: "Kits" present, default unchanged
def test_math_check_keeps_use_kit(...): ...
```

- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Write `kits.json`, plus the math_check fix if one is needed.**
- [ ] **Step 4: Run the tests and the full suite; all pass.**
- [ ] **Step 5: Commit.** `feat(kits): Kits studio workflow`

---

### Task 10: Eval metrics for the four-way comparison

**Files:**
- Modify: `backend/app/workflow/evaluate.py` (`COLUMNS`, `_scene_metrics`, `_final_layout`), `backend/scripts/eval_summary.py`
- Test: `backend/tests/test_workflow_evaluate.py`, `backend/tests/test_eval_phase3.py`

**Interfaces:**
- New CSV columns, appended at the end so old CSVs still parse in the summary:
  - `safe_kit_visits`: count of `safe_kit` node runs;
  - `spec_failed`: whether any `spec_coder_kits` run has branch `failed`, or a v2 spec run fell back;
  - `unlabelled_objects`: report-only count;
  - `occupancy`: JSON list of 12 floats.
- `_final_layout` runs `check_layout(probe, relations, check_unlabelled=True)` once, counts `unlabelled_object` defects into `unlabelled_objects`, and **excludes** them from `final_blocking_defects`, `final_warnings` and `final_layout_score`, so the existing columns mean the same as before.
- `occupancy_grid(snapshot: Snapshot) -> list[float]` in `layout_checks.py`: for the last snapshot of the last beat, the share of each of 4×3 equal cells of the safe area covered by the union of visible non-title boxes, rounded to 3 places.
- `eval_summary.py` adds three rows per CSV:
  - "Fallback rate", as the share of scenes with `fallback_visits > 0` or `safe_kit_visits > 0`;
  - "Mean unlabelled objects/scene";
  - "Layout similarity", as the mean pairwise cosine similarity of `occupancy` vectors across all ready scenes, `n/a` if fewer than 2.

- [ ] **Step 1: Write the failing tests**

```python
def test_occupancy_grid_full_and_empty(): ...       # one box covering safe area -> all 1.0; nothing -> all 0.0
def test_final_layout_separates_unlabelled(...): ...  # stub probe with one unlabelled shape: unlabelled_objects == 1, final_blocking_defects == 0
def test_summary_new_rows(tmp_path): ...            # two synthetic CSVs; similarity of identical vectors == 1.00
def test_summary_reads_old_csv_without_new_columns(tmp_path): ...
```

- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement the columns, `occupancy_grid` and the summary rows.**
- [ ] **Step 4: Run the tests and the full suite; all pass.**
- [ ] **Step 5: Commit.** `feat(eval): fallback, unlabelled and layout-similarity metrics`

---

### Task 11: Wave-1 live gate (D21), with no code changes

- [ ] **Step 1: Check for running productions.** Make sure no production is running on the dev server (`GET /api/runs?status=running` is empty, or ask the user). Edits are finished at this point, so `--reload` will not fire.
- [ ] **Step 2: Run the Kits studio on the two gate topics.**

```bash
cd backend && printf 'Why does a boat float on water\nHow does binary search work\n' > /tmp/gate2.txt
ANIMIND_VISION_MODEL_FALLBACK=qwen/qwen3.8-27b uv run python -m app.workflow.evaluate --workflow Kits --topics /tmp/gate2.txt --out docs/results/eval-kits-gate.csv
ANIMIND_VISION_MODEL_FALLBACK=qwen/qwen3.8-27b uv run python -m app.workflow.evaluate --workflow "Quality v2" --topics /tmp/gate2.txt --out docs/results/eval-qv2-gate.csv
uv run python scripts/eval_summary.py docs/results/eval-kits-gate.csv docs/results/eval-qv2-gate.csv
```

(Use the built-in names exactly as `sync_builtin_workflows` registers them; check them with `--workflow` errors if unsure.)
- [ ] **Step 3: Apply the D21 gate.** Pass means both of:
  - both topics produce a video with `fallback_visits == 0` on every scene and `safe_kit_visits` > 0 on at most one scene per topic;
  - `unlabelled_objects` is 0 on every Kits scene, and the mean `final_blocking_defects` is ≤ Quality v2's.
- [ ] **Step 4: Record the gate result.** Write `docs/results/phase3b-gate.md` with the summary table, one contact-sheet path per topic, and the pass/fail verdict. Commit it. **If the gate fails, stop and show the user the frames before Task 12.**

---

### Task 12: Wave-2 kits (`force_diagram`, `plot`, `timeline`)

**Files:**
- Create: `backend/app/pipeline/kits/force_diagram.py`, `backend/app/pipeline/kits/plot.py`, `backend/app/pipeline/kits/timeline.py`
- Modify: `backend/app/prompts/spec_coder_kits.py` (one GOOD example for `force_diagram`)
- Test: `backend/tests/test_kits_wave2.py`

**Interfaces:**
- **`force_diagram`**
  - Slots: `body: {label: KitLabel, icon: IconName = None}`, `forces: list[{label: KitLabel, direction: Literal["up","down","left","right"], magnitude: Literal[1,2,3] = 2}]` with 1–4 items, `ground: bool = False`, `fluid: KitLabel | None = None`.
  - Layout: a body tile at the centre. Each force is an `Arrow` from the body's edge centre on that side, length 0.8 × magnitude, labelled at its tip with `next_to(arrow, direction)`. Ground is a decor `Line` under the body. Fluid is a translucent blue rect behind the lower half of the body, labelled.
  - Items: `body`, `force1..N`. Checklist: `"Forces on <body>: <f1> (<dir>), …"`. `use_when`: "forces acting on one body".
- **`plot`**
  - Slots: `x_label`, `y_label`: KitLabel; `curves: list[{expr: str, label: KitLabel}]` with 1–2 items, using `_safe_expr`; `x_range: list[float] = [0, 5, 1]`; `y_range: list[float] = [0, 5, 1]`; `marks: list[{x: float, label: KitLabel}]` with 0–3 items.
  - Layout: `Axes` 9×3.8 with axis labels. Curve labels sit at the curve's right end. Each mark is a `Dot` on the first curve with its label above.
  - Items: `axes`, `curve1..N`, `mark1..N`. Checklist: `"A graph of <y_label> against <x_label> shows <curve labels>."` `use_when`: "a quantity changing with another".
- **`timeline`**
  - Slots: `events: list[{label: KitLabel, time: KitLabel | None = None, icon: IconName = None}]` with 2–6 items.
  - Layout: a horizontal decor `Line` across the band, with tick dots spaced evenly. Event tiles (2.0×1.3) alternate above and below the line, with the time text next to each tick.
  - Items: `event1..N`. Checklist: `"Events shown in order: …"`. `use_when`: "events or stages in time order".

- [ ] **Step 1: Write the failing tests.** For each kit: slot bounds, golden child IDs, and min- and max-slot render probes with no blocking defects. Also check that `force_diagram`'s arrow/body and arrow/label pairs are exempt, and that the prompt example validates.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement the three kits and the prompt example.**
- [ ] **Step 4: Run the tests, including `-m render`, plus the full suite; all pass.**
- [ ] **Step 5: Commit.** `feat(kits): force_diagram, plot and timeline kits`

---

### Task 13: Four-studio evaluation (D15), with no code changes

- [ ] **Step 1: Run all four studios on the 10 topics.** Run them one after another to stay under Groq limits. For each studio in (`Direct code`, `Default`, `Quality v2`, `Kits`):

```bash
ANIMIND_VISION_MODEL_FALLBACK=qwen/qwen3.8-27b uv run python -m app.workflow.evaluate --workflow "<studio>" --topics scripts/topics_eval10.txt --out docs/results/eval-<slug>.csv
```

- [ ] **Step 2: Summarise.** `uv run python scripts/eval_summary.py docs/results/eval-direct.csv docs/results/eval-default.csv docs/results/eval-qv2.csv docs/results/eval-kits.csv > docs/results/phase3b-eval.md`
- [ ] **Step 3: Prepare the human labelling sheet.** Write `docs/results/phase3b-human-labels.csv` with one row per ready scene and the columns `studio, topic, scene_idx, video, overlap, unlabelled_object, off_frame, wrong_or_missing_content, visual_matches_narration` (left blank for the user). Add a note in `phase3b-eval.md` that 10 topics and one annotator fall short of the research's ~30 topics and two annotators with κ.
- [ ] **Step 4: Commit.** `docs: phase 3b four-studio evaluation results`
