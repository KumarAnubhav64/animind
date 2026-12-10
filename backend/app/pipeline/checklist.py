"""Build visual checks from scene requirements and assemble their evidence."""

from __future__ import annotations

import re
from itertools import islice
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel

from app.pipeline.kits.registry import kit_outline
from app.schemas.spec import SceneSpec, SpecAction, SpecActionV2


class CheckItem(BaseModel):
    id: str
    text: str
    object_ids: list[str]
    kind: Literal["spec", "relevance"]


def _action_check(action: SpecAction) -> tuple[str, list[str]] | None:
    object_id = action.id
    v2 = action if isinstance(action, SpecActionV2) else None
    if action.op == "add_shape" and object_id:
        filled = v2 is not None and (
            v2.fill_opacity > 0 if v2.fill_opacity is not None else bool(v2.fill)
        )
        color = (v2.fill if filled and v2 else None) or action.color
        if not color and not filled:
            return None
        shape = (action.shape or "circle").lower()
        shape = "rectangle" if shape == "rect" else shape
        description = " ".join(part for part in (color, "filled" if filled else None, shape) if part)
        text = f"`{object_id}` is a {description}"
        if v2 and v2.width and v2.height:
            if v2.width > v2.height:
                text += " wider than it is tall"
            elif v2.height > v2.width:
                text += " taller than it is wide"
        return text + ".", [object_id]

    if action.op == "connect" and action.from_id and action.to:
        style = (v2.style or "arrow").strip().lower() if v2 else "arrow"
        connector = {"line": "line", "double": "double-headed arrow"}.get(style, "arrow")
        name = f"{connector} `{object_id}`" if object_id else f"The {connector}"
        ids = [object_id] if object_id else []
        relation = "points from" if connector == "arrow" else "connects"
        return f"{name} {relation} `{action.from_id}` to `{action.to}`.", [*ids, action.from_id, action.to]

    if action.op == "label" and action.target and action.text:
        name = f"Label `{object_id}`" if object_id else "The label"
        ids = [object_id] if object_id else []
        return f'{name} "{action.text}" for `{action.target}` is legible.', [*ids, action.target]

    if action.op == "add_text" and object_id and action.text:
        return f'Text `{object_id}` "{action.text}" is legible.', [object_id]
    if action.op == "add_equation" and object_id and action.tex:
        return f'The equation `{object_id}` "{action.tex}" is legible.', [object_id]
    return None


def build_checklist(
    spec: SceneSpec | None, narration: str, visual_description: str, max_items: int = 12,
) -> list[CheckItem]:
    """Keep spec order and reserve space for up to two relevance checks."""
    limit = max(max_items, 0)
    sentences = dict.fromkeys(
        re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0]
        for text in (narration, visual_description) if text.strip()
    )
    kit_checks = [
        (text, ids) for beat in spec.beats for action in beat.actions
        if isinstance(action, SpecActionV2) and (outline := kit_outline(action))
        for text, ids in outline.checks
    ] if spec is not None else []
    reserved = min(limit, 2)
    items = [
        CheckItem(id=f"c{index}", text=text, object_ids=ids, kind="relevance")
        for index, (text, ids) in enumerate(kit_checks[:reserved], 1)
    ]
    relevance = list(sentences)[:limit - len(items) if not items else reserved - len(items)]
    if spec is not None:
        checks = (
            check for beat in spec.beats for action in beat.actions
            if (check := _action_check(action)) is not None
        )
        for text, ids in islice(checks, limit - len(relevance) - len(items)):
            items.append(CheckItem(id=f"c{len(items) + 1}", text=text, object_ids=ids, kind="spec"))
    for sentence in relevance:
        items.append(CheckItem(
            id=f"c{len(items) + 1}", text=f"The frames visually show: {sentence}",
            object_ids=[], kind="relevance",
        ))
    return items


def contact_sheet(frames: list[Path], out: Path, cols: int = 4, width: int = 1280) -> Path:
    """Arrange chronological frames left to right with visible frame numbers."""
    if not frames or cols < 1 or width < cols:
        raise ValueError("contact sheet needs frames and at least one pixel per column")
    tile_width = width // cols
    with Image.open(frames[0]) as first:
        tile_height = max(1, round(first.height * tile_width / first.width))
    rows = (len(frames) + cols - 1) // cols
    sheet = Image.new("RGB", (width, rows * tile_height))
    draw = ImageDraw.Draw(sheet)
    for index, frame in enumerate(frames):
        row, col = divmod(index, cols)
        x, y = col * tile_width, row * tile_height
        with Image.open(frame) as image:
            image = ImageOps.contain(image.convert("RGB"), (tile_width, tile_height), Image.Resampling.LANCZOS)
            sheet.paste(image, (x + (tile_width - image.width) // 2, y + (tile_height - image.height) // 2))
        number = str(index + 1)
        sx, sy = x + 5, y + 4
        left, top, right, bottom = draw.textbbox((sx, sy), number)
        draw.rectangle((left - 2, top - 2, right + 2, bottom + 2), fill="black")
        draw.text((sx, sy), number, fill="white")
    sheet.save(out)
    return out
