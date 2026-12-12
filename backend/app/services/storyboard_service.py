"""Storyboard service: Writer -> Director -> Producer studio pipeline + persistence."""

import asyncio
import contextlib
import json
import logging
import re

from app.db.models import Project
from app.db.repositories import message_repo, project_repo, scene_repo, workflow_repo
from app.pipeline.events import publish
from app.workflow.registry import get_node_type, load_builtin_nodes
from app.workflow.runner import run_studio_workflow
from app.workflow.store import snapshot_for, sync_builtin_default
from app.workflow.types import Workflow

logger = logging.getLogger("animind.storyboard")


def _sanitize_text(text: str) -> str:
    """Remove Unicode control characters that break Manim Text() rendering."""
    return "".join(c for c in text if ord(c) >= 32 or c in "\n\t")


def for_each_scene_params(wf: Workflow) -> dict:
    """Resolved params of the workflow's ``for_each_scene`` node (defaults if absent)."""
    load_builtin_nodes()
    cls = get_node_type("for_each_scene")
    nodes = [n for n in wf.nodes if n.type == "for_each_scene"]
    params = cls.resolve_params(nodes[0].params if nodes else {})
    params["max_scenes"] = cls.effective_param(params, "max_scenes")
    return params


def create_project(
    topic: str, audience_level: str, subject: str | None, workflow_id: str | None = None
) -> Project:
    """Persist a project immediately so the UI can subscribe before agents run.

    The project keeps a snapshot of the workflow it will run with. Raises
    ValueError for an unknown ``workflow_id``."""
    if workflow_id:
        row = workflow_repo.get(workflow_id)
        if row is None:
            raise ValueError(f"Unknown workflow: {workflow_id}")
    else:
        try:
            row = workflow_repo.get_default()
        except LookupError:
            sync_builtin_default()
            row = workflow_repo.get_default()
    return project_repo.create(
        topic=topic,
        audience_level=audience_level,
        subject=subject,
        status="drafting",
        workflow_id=row.id,
        workflow_snapshot=row.graph_json,
    )


_storyboard_tasks: dict[str, asyncio.Task] = {}


def start_storyboard(project_id: str) -> asyncio.Task:
    """Run storyboard generation in the background, keeping a reference so the
    task is not garbage-collected and can be cancelled (e.g. on delete)."""
    task = asyncio.create_task(generate_storyboard(project_id), name=f"storyboard-{project_id}")
    _storyboard_tasks[project_id] = task

    def _done(finished: asyncio.Task) -> None:
        if _storyboard_tasks.get(project_id) is finished:
            _storyboard_tasks.pop(project_id, None)
        if not finished.cancelled() and finished.exception() is not None:
            logger.error("storyboard task for %s crashed", project_id, exc_info=finished.exception())

    task.add_done_callback(_done)
    return task


def storyboard_running(project_id: str) -> bool:
    task = _storyboard_tasks.get(project_id)
    return task is not None and not task.done()


async def cancel_storyboard(project_id: str) -> None:
    task = _storyboard_tasks.get(project_id)
    if task is None or task.done():
        return
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await task


async def generate_storyboard(project_id: str):
    """Run Writer -> Director -> Producer and persist the resulting scenes."""
    project = project_repo.get(project_id)
    if project is None:
        return
    # Save user message (the topic)
    message_repo.create(
        project_id=project_id, role="user", content=project.topic,
    )
    await publish(
        project.id,
        {"type": "workflow", "agent": "Studio", "node": "start", "message": "Starting Writer → Director → Producer storyboard review.", "details": {}},
    )
    try:
        workflow = snapshot_for(project)
        max_scenes = for_each_scene_params(workflow)["max_scenes"]
        storyboard, outline = await run_studio_workflow(
            workflow,
            project.id,
            project.topic,
            project.audience_level,
            project.subject,
        )
        n_scenes = len(storyboard.scenes)
        if n_scenes > max_scenes:
            raise ValueError(
                f"Director returned {n_scenes} scenes after revisions; this workflow allows {max_scenes}."
            )
        if outline is not None:
            project_repo.update(project.id, outline_json=json.dumps(outline, ensure_ascii=False))
        if storyboard.title:
            project_repo.update(project.id, title=_sanitize_text(storyboard.title)[:120])
        for i, scene_plan in enumerate(storyboard.scenes):
            scene_repo.create(
                project_id=project.id,
                idx=i,
                title=_sanitize_text(scene_plan.title),
                narration=_sanitize_text(scene_plan.narration),
                visual_description=_sanitize_text(scene_plan.visual_description),
                equation_shots=[shot.model_dump() for shot in scene_plan.equation_shots]
                if scene_plan.equation_shots else None,
                kit_draft=scene_plan.kit_draft,
                status="pending",
            )
        # Save assistant acknowledgment
        scene_list = "\n".join(
            f"{i+1}. **{s.title}** — {s.narration[:80]}..."
            for i, s in enumerate(storyboard.scenes[:n_scenes])
        )
        message_repo.create(
            project_id=project_id,
            role="assistant",
            content=(
                f"I've planned **{n_scenes} scenes** for your explainer video:\n\n"
                f"{scene_list}\n\n"
                "Starting production now — each scene will be rendered as a separate animation."
            ),
        )
        await publish(
            project.id,
            {
                "type": "workflow",
                "agent": "Studio",
                "node": "storyboard",
                "message": f"Storyboard complete with {n_scenes} production scenes.",
                "details": {"scenes": n_scenes},
            },
        )
        await publish(project.id, {"type": "storyboard", "project_id": project.id})
    except Exception as error:  # noqa: BLE001
        message = f"{type(error).__name__}: {error}"
        project_repo.update(project.id, status="failed", error=message[:2000])
        message_repo.create(
            project_id=project_id, role="assistant",
            content=f"Sorry, production failed: {message[:500]}",
        )
        await publish(
            project.id,
            {
                "type": "workflow",
                "agent": "Studio",
                "node": "storyboard_failed",
                "message": message,
                "details": {"error": message},
            },
        )
        await publish(
            project.id,
            {"type": "project", "status": "failed", "error": message},
        )
