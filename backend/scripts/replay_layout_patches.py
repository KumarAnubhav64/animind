"""Replay the first free-layout failure per saved scene and production run."""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
from pathlib import Path
from time import monotonic

from app.schemas.spec import SceneSpecV2
from app.workflow.nodes._layout_patch import try_layout_patch
from app.workflow.types import NodeContext

BACKEND = Path(__file__).resolve().parents[1]

QUERY = """
SELECT json_extract(coder.artifacts_json, '$.spec') AS spec_path,
       layout.project_id, layout.scene_id, layout.run_id, layout.summary_json, scenes.duration_s
FROM node_runs AS layout
JOIN node_runs AS coder ON (
    coder.project_id = layout.project_id AND coder.scene_id = layout.scene_id
    AND coder.run_id IS layout.run_id AND coder.graph_node_id = 'free_coder'
    AND coder.visit = 1 AND coder.status = 'done'
)
JOIN scenes ON scenes.id = layout.scene_id
WHERE layout.graph_node_id = 'free_layout' AND layout.visit = 1
  AND layout.status = 'done' AND layout.branch = 'defects'
  AND (? IS NULL OR layout.project_id = ?)
ORDER BY layout.started_at, layout.id
"""


def load_cases(database: Path, project_id: str | None) -> list[sqlite3.Row]:
    uri = database.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(QUERY, (project_id, project_id)).fetchall()


async def replay(case: sqlite3.Row, media: Path, strategy: str) -> dict:
    result = {key: case[key] for key in ("project_id", "scene_id", "run_id")}
    summary = json.loads(case["summary_json"] or "{}")
    started = monotonic()
    try:
        spec_path = (media / (case["spec_path"] or "")).resolve()
        if not spec_path.is_relative_to(media):
            raise ValueError("spec path outside media")
        spec = SceneSpecV2.model_validate_json(spec_path.read_text())
    except (OSError, ValueError):
        return {**result, "layout_patch_result": "missing_spec"}
    if not summary.get("layout_defects"):
        return {**result, "layout_patch_result": "missing_evidence"}
    state = {"layout_defects": summary["layout_defects"], "audio_duration": case["duration_s"]}
    ctx = NodeContext(graph_node_id="patch_replay", visit=1, project_id=case["project_id"])
    update = await try_layout_patch(spec, state, ctx, "v1", strategy)
    return {
        **result, "before_blocking": summary.get("blocking"),
        "layout_patch_result": update["layout_patch_result"],
        **update.get("layout_patch_metrics", {}),
        "seconds": round(monotonic() - started, 3),
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=BACKEND / "animind.db")
    parser.add_argument("--media", type=Path, default=BACKEND / "media")
    parser.add_argument("--project")
    parser.add_argument("--strategy", choices=["suggestions_first", "patch_model"], default="suggestions_first")
    args = parser.parse_args()
    for case in load_cases(args.db, args.project):
        print(json.dumps(await replay(case, args.media.resolve(), args.strategy)), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
