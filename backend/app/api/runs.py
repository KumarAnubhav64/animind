"""Run history, artifact serving and per-workflow results."""
from __future__ import annotations

import json
import mimetypes
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.db.models import NodeRun
from app.db.repositories import node_run_repo, project_repo, scene_repo, workflow_repo
from app.storage import media_root
from app.workflow.store import snapshot_for
from app.workflow.types import Workflow

router = APIRouter(prefix="/api")

ARTIFACT_PREFIX = "/api/artifacts/"
_TEXT_TYPES = {".py": "text/plain", ".json": "application/json", ".mp4": "video/mp4",
               ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


class NodeRunOut(BaseModel):
    id: str
    run_id: str | None
    graph_node_id: str
    node_type: str
    scene_id: str | None
    scene_idx: int | None
    visit: int
    status: str
    branch: str | None
    started_at: str
    finished_at: str | None
    seconds: float | None
    summary: dict = Field(default_factory=dict)
    artifacts: dict[str, str] = Field(default_factory=dict)


class ProjectWorkflowOut(BaseModel):
    workflow: Workflow
    runs: list[NodeRunOut]


class WorkflowResult(BaseModel):
    workflow_id: str
    name: str
    projects: int
    scenes: int
    videos_made: int
    scene_pass_rate: float
    mean_takes_per_scene: float
    layout_defects_per_scene: float | None
    vision_check_fails_per_scene: float | None
    minutes_per_scene: float


def _loads(raw: str | None) -> dict:
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _seconds(row: NodeRun) -> float | None:
    if row.finished_at is None:
        return None
    return round((row.finished_at - row.started_at).total_seconds(), 1)


def _url(stored: str) -> str:
    return ARTIFACT_PREFIX + quote(stored, safe="/")


@router.get("/projects/{project_id}/workflow", response_model=ProjectWorkflowOut)
def project_workflow(project_id: str):
    project = project_repo.get(project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    idx_by_scene = {s.id: s.idx for s in scene_repo.list_for_project(project_id)}
    runs = [
        NodeRunOut(
            id=r.id,
            run_id=r.run_id,
            graph_node_id=r.graph_node_id,
            node_type=r.node_type,
            scene_id=r.scene_id,
            scene_idx=idx_by_scene.get(r.scene_id) if r.scene_id else None,
            visit=r.visit,
            status=r.status,
            branch=r.branch,
            started_at=r.started_at.isoformat(),
            finished_at=r.finished_at.isoformat() if r.finished_at else None,
            seconds=_seconds(r),
            summary=_loads(r.summary_json),
            artifacts={k: _url(str(v)) for k, v in _loads(r.artifacts_json).items()},
        )
        for r in node_run_repo.list_for_project(project_id)
    ]
    return ProjectWorkflowOut(workflow=snapshot_for(project), runs=runs)


@router.get("/artifacts/{path:path}")
def get_artifact(path: str):
    root = media_root()
    relative_path = Path(path)
    if not path or relative_path.is_absolute() or ".." in relative_path.parts:
        raise HTTPException(404, "Not found")
    try:
        resolved = (root / relative_path).resolve()
    except (OSError, RuntimeError, ValueError):
        raise HTTPException(404, "Not found")
    if resolved == root or not resolved.is_relative_to(root):
        raise HTTPException(404, "Not found")
    if resolved.is_dir():
        files = sorted(p for p in resolved.iterdir() if not p.is_symlink() and p.is_file())
        return {"files": [_url(p.relative_to(root).as_posix()) for p in files]}
    if not resolved.is_file():
        raise HTTPException(404, "Not found")
    media_type = _TEXT_TYPES.get(resolved.suffix.lower()) or mimetypes.guess_type(resolved.name)[0]
    return FileResponse(resolved, media_type=media_type or "application/octet-stream")


def _latest(rows: list[NodeRun]) -> list[NodeRun]:
    """Rows of the scene's most recently started run_id."""
    if not rows:
        return []
    last = max(rows, key=lambda r: (r.started_at, r.id))
    return [r for r in rows if r.run_id == last.run_id]


def _node_types(wf) -> set[str]:
    """Node types a workflow contains: a metric for a step it lacks is 'not measured', not 0."""
    try:
        return {node.get("type") for node in json.loads(wf.graph_json).get("nodes", [])}
    except (ValueError, AttributeError):
        return set()


@router.get("/results", response_model=list[WorkflowResult])
def results():
    builtin_default = workflow_repo.get_builtin("Default")
    default_id = (builtin_default or workflow_repo.get_default()).id  # legacy projects ran the built-in Default
    workflows = workflow_repo.list()
    projects_by_wf: dict[str, list] = defaultdict(list)
    for p in project_repo.list():
        projects_by_wf[p.workflow_id or default_id].append(p)
    out: list[WorkflowResult] = []
    for wf in workflows:
        projects = projects_by_wf.get(wf.id, [])
        scenes = passed = renders = fails = 0
        types = _node_types(wf)
        layout = secs = 0.0
        for p in projects:
            runs_by_scene: dict[str, list[NodeRun]] = defaultdict(list)
            for r in node_run_repo.list_for_project(p.id):
                if r.scene_id:
                    runs_by_scene[r.scene_id].append(r)
            for scene in scene_repo.list_for_project(p.id):
                scenes += 1
                rows = runs_by_scene.get(scene.id, [])
                latest = _latest(rows)
                if scene.status == "ready" and not any(r.branch == "gave_up" for r in latest):
                    passed += 1
                renders += sum(1 for r in latest if r.node_type == "render")
                fails += sum(1 for r in latest if r.node_type in ("vision_checks", "vision_qa") and r.branch in ("fail", "reject", "gave_up"))
                types |= {r.node_type for r in latest}
                checks = [r for r in latest if r.node_type == "layout_check"]
                if checks:
                    last = max(checks, key=lambda r: (r.started_at, r.id))
                    layout += float(_loads(last.summary_json).get("blocking") or 0)
                secs += sum(_seconds(r) or 0.0 for r in rows)

        def per(x: float) -> float:
            return round(x / scenes, 3) if scenes else 0.0

        out.append(WorkflowResult(
            workflow_id=wf.id,
            name=wf.name,
            projects=len(projects),
            scenes=scenes,
            videos_made=sum(1 for p in projects if p.status == "ready"),
            scene_pass_rate=per(passed),
            mean_takes_per_scene=per(renders),
            layout_defects_per_scene=per(layout) if "layout_check" in types else None,
            vision_check_fails_per_scene=per(fails) if types & {"vision_checks", "vision_qa"} else None,
            minutes_per_scene=per(secs / 60),
        ))
    return out
