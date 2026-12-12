"""Run a workflow's compiled studio and scene scopes (spec 5.5, 5.9.3).

Project-scope nodes (storyboard gate, for-each-scene, stitch, fail project)
stay with the services; this module runs the two LangGraph scopes and
persists one ``node_runs`` row per node visit.
"""
from __future__ import annotations

import logging
from uuid import uuid4
from typing import Awaitable, Callable

from app.agents.scene_graph import SceneResult, _as_result, scene_dir
from app.config import get_settings
from app.db.models import Scene
from app.db.repositories import node_run_repo
from app.pipeline.events import publish
from app.schemas import Storyboard
from app.workflow.compiler import RECURSION_LIMIT, RunContext, compile_scope
from app.workflow.registry import get_node_type
from app.workflow.store import effective_node_param
from app.workflow.types import NodeRunRecord, RunRecorder, Workflow

logger = logging.getLogger("animind.workflow")


def db_recorder(
    project_id: str, scene_id: str | None, run_id: str | None = None, *, scene_idx: int | None = None,
) -> RunRecorder:
    """Recorder writing ``node_runs``: ``running`` opens a row keyed by
    (graph_node_id, visit); the next record for that key closes it."""
    open_rows: dict[tuple[str, int], str] = {}

    async def record(rec: NodeRunRecord) -> None:
        rec = rec.model_copy(update={"project_id": project_id, "scene_id": scene_id, "run_id": run_id})
        key = (rec.graph_node_id, rec.visit)
        try:
            if rec.status == "running":
                open_rows[key] = node_run_repo.start(rec)
            else:
                row_id = open_rows.pop(key, None)
                if row_id is None:
                    node_run_repo.start(rec)
                else:
                    node_run_repo.finish(row_id, rec)
        except Exception:  # noqa: BLE001 - run records must never break production
            logger.warning("could not record node run %s#%s", rec.graph_node_id, rec.visit, exc_info=True)
        if run_id is not None:
            node = get_node_type(rec.node_type)
            await publish(project_id, {
                "type": "node_run",
                "agent": node.agent_label or node.label,
                "graph_node_id": rec.graph_node_id,
                "scene_id": scene_id,
                "scene_idx": scene_idx,
                "run_id": run_id,
                "visit": rec.visit,
                "status": rec.status,
                "branch": rec.branch,
                "started_at": rec.started_at.replace(tzinfo=None).isoformat(),
                "message": f"{node.label} {rec.status}",
            })

    return record


async def run_studio_workflow(
    wf: Workflow, project_id: str, topic: str, audience_level: str, subject: str | None
) -> tuple[Storyboard, dict | None]:
    """Run topic_input .. storyboard gate. Returns (storyboard, writer outline)."""
    graph = compile_scope(wf, "studio", RunContext(project_id=project_id), recorder=db_recorder(project_id, None, uuid4().hex))
    final = await graph.ainvoke(
        {
            "topic": topic,
            "project_id": project_id,
            "audience_level": audience_level,
            "scene_limit": effective_node_param(
                wf, "for_each_scene", "max_scenes", absent=get_settings().max_scenes,
            ),
            "subject": subject,
            "research_brief": None,
            "equation_direction": any(node.type in {"spec_coder", "spec_coder_kits"} for node in wf.nodes),
            "outline": None,
            "storyboard": None,
            "issues": [],
            "revisions": 0,
            "approved": False,
            "visits": {},
            "branches": {},
        },
        config={"recursion_limit": RECURSION_LIMIT},
    )
    return Storyboard(**final["storyboard"]), final.get("outline")


async def run_scene_workflow(
    wf: Workflow,
    scene: Scene,
    *,
    context: str,
    project_topic: str,
    recent_specs: str,
    on_update: Callable[[dict], Awaitable[None]] | None,
) -> SceneResult:
    """Run the scene scope for one scene. ``on_update`` receives
    ``{"node": <graph node id>, "graph_node_id": <same>, "update": <dict>}``."""
    project_id, scene_id = scene.project_id, scene.id
    ctx = RunContext(
        project_id=project_id,
        scene_id=scene_id,
        workdir=scene_dir(get_settings().media_dir, project_id, scene_id),
    )
    graph = compile_scope(
        wf, "scene", ctx, recorder=db_recorder(project_id, scene_id, uuid4().hex, scene_idx=scene.idx),
    )
    initial = {
        "project_id": project_id,
        "scene_id": scene_id,
        "scene_idx": scene.idx,
        "title": scene.title,
        "narration": scene.narration,
        "visual_description": scene.visual_description or "",
        "equation_shots": scene.equation_shots,
        "kit_draft": scene.kit_draft,
        "context": context,
        "recent_specs": recent_specs,
        "project_topic": project_topic,
        "audio_path": None,
        "audio_duration": None,
        "muted": False,
        "code": None,
        "error": None,
        "attempts": 0,
        "status": "pending",
        "video_path": None,
        "duration_s": None,
        "fell_back": False,
        "critiqued": False,
        "qa_attempts": 0,
        "qa_exhausted": False,
        "spec_json": None,
        "treatment_md": None,
        "visits": {},
        "branches": {},
    }
    events: list[dict] = []
    final_state: dict = {**initial}
    async for chunk in graph.astream(initial, stream_mode="updates", config={"recursion_limit": RECURSION_LIMIT}):
        for node_id, update in chunk.items():
            if not update:
                continue
            events.append({"node": node_id, **update})
            final_state.update(update)
            if on_update:
                await on_update({"node": node_id, "graph_node_id": node_id, "update": update})

    result = _as_result(final_state, events)
    result["treatment_md"] = final_state.get("treatment_md")  # type: ignore[typeddict-unknown-key]
    return result
