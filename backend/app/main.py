import asyncio
import json
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sse_starlette.sse import EventSourceResponse

from app.agents.tts import speech_model_and_voice
from app.api.runs import router as runs_router
from app.api.workflows import router as workflows_router
from app.config import get_settings
from app.db import init_db, message_repo, project_repo, scene_repo
from app.db.repositories import node_run_repo, workflow_repo
from app.pipeline.events import forget, history, subscribe, unsubscribe
from app.schemas import MessageCreate, MessageOut, ProjectCreate, ProjectOut, ProjectSummary, SceneOut, SceneUpdate
from app.services import job_manager, production_service
from app.services.storyboard_service import create_project as persist_project
from app.services.media_cleanup import delete_project_media
from app.services.storyboard_service import cancel_storyboard, start_storyboard
from app.storage import resolve_stored
from app.workflow.store import effective_node_param, load_default_workflow, sync_builtin_workflows
from app.workflow.types import Workflow

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("animind")

app = FastAPI(title="AniMind", version="0.1.0")
app.include_router(workflows_router)
app.include_router(runs_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins + [
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    init_db()
    Path(get_settings().media_dir).mkdir(parents=True, exist_ok=True)
    production_service.reconcile_ready_projects()
    sync_builtin_workflows()
    node_run_repo.close_running("interrupted")


@app.get("/api/health")
async def health():
    return {"ok": True}


def _project_out(project_id: str) -> ProjectOut:
    project = project_repo.get(project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    data = project.to_dict()
    data["scenes"] = [SceneOut(**s.to_dict()).model_dump() for s in scene_repo.list_for_project(project_id)]
    return ProjectOut(**data)


# ---------------------------------------------------------------- projects


@app.get("/api/projects", response_model=list[ProjectSummary])
def list_projects(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    # Plain `def`: FastAPI runs it in the threadpool, so the blocking DB call
    # never stalls the event loop (and the SSE streams on it).
    return project_repo.list_summaries(limit=limit, offset=offset)


@app.post("/api/projects", response_model=ProjectOut)
async def create_project(req: ProjectCreate):
    if not get_settings().groq_api_key:
        raise HTTPException(503, "ANIMIND_GROQ_API_KEY is not configured")
    try:
        project = persist_project(req.topic, req.audience_level, req.subject, workflow_id=req.workflow_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    start_storyboard(project.id)
    return _project_out(project.id)


@app.get("/api/projects/{project_id}", response_model=ProjectOut)
async def get_project(project_id: str):
    return _project_out(project_id)


@app.delete("/api/projects/{project_id}", status_code=204)
async def delete_project(project_id: str):
    if project_repo.get(project_id) is None:
        raise HTTPException(404, "Project not found")
    if job_manager.is_busy(project_id):
        raise HTTPException(409, "Cannot delete a project while production is running")
    await cancel_storyboard(project_id)
    project_repo.delete(project_id)
    forget(project_id)
    try:
        await asyncio.to_thread(delete_project_media, project_id)
    except ValueError:
        logger.warning("skipped media deletion for unusual project id %r", project_id)
    return Response(status_code=204)


@app.post("/api/projects/{project_id}/produce")
async def produce(project_id: str):
    if project_repo.get(project_id) is None:
        raise HTTPException(404, "Project not found")
    # One job at a time: any currently running job (this project or another)
    # is purged and this request becomes the only active production job.
    await job_manager.run_exclusive(
        project_id, production_service.produce_project(project_id)
    )
    return {"started": True}


@app.post("/api/scenes/{scene_id}/regenerate")
async def regenerate(scene_id: str):
    scene = scene_repo.get(scene_id)
    if scene is None:
        raise HTTPException(404, "Scene not found")
    await job_manager.run_exclusive(
        scene.project_id, production_service.regenerate_scene(scene.project_id, scene_id)
    )
    return {"started": True}


@app.patch("/api/scenes/{scene_id}", response_model=SceneOut)
async def update_scene(scene_id: str, req: SceneUpdate):
    fields = {k: v for k, v in req.model_dump().items() if v is not None}
    if not fields:
        raise HTTPException(400, "Nothing to update")
    current = scene_repo.get(scene_id)
    if current is None:
        raise HTTPException(404, "Scene not found")
    if job_manager.is_busy(current.project_id):
        raise HTTPException(409, "Cannot edit a project while production is running")
    if "narration" in fields and fields["narration"] != current.narration:
        fields["equation_shots"] = None
    scene = scene_repo.update(scene_id, **fields)
    if scene is None:
        raise HTTPException(404, "Scene not found")
    # Title/narration are generation inputs. In sequential mode, changing an
    # earlier scene also invalidates every downstream continuity-dependent scene.
    if "title" in fields or "narration" in fields:
        affected = [
            item
            for item in scene_repo.list_for_project(scene.project_id)
            if item.idx >= scene.idx
        ]
        for item in affected:
            scene_repo.update(
                item.id,
                status="pending",
                manim_code=None,
                video_path=None,
                audio_path=None,
                duration_s=None,
                attempts=0,
                spec_json=None,
                error=None,
            )
        project_repo.update(
            scene.project_id,
            status="drafting",
            final_video_path=None,
            error=None,
        )
        scene = scene_repo.get(scene_id)
    return SceneOut(**scene.to_dict())


# ---------------------------------------------------------------- streaming


@app.get("/api/projects/{project_id}/events")
async def events(project_id: str):
    queue = subscribe(project_id)

    async def gen():
        try:
            while True:
                event = await asyncio.wait_for(queue.get(), timeout=600)
                yield {"data": json.dumps(event)}
                if event.get("type") == "project" and event.get("status") in (
                    "ready",
                    "failed",
                ):
                    break
        except asyncio.TimeoutError:
            yield {"data": json.dumps({"type": "ping"})}
        finally:
            unsubscribe(project_id, queue)

    return EventSourceResponse(gen())


@app.get("/api/projects/{project_id}/events/history")
async def event_history(project_id: str):
    if project_repo.get(project_id) is None:
        raise HTTPException(404, "Project not found")
    return {"events": history(project_id)}


def _default_workflow() -> tuple[str | None, str, Workflow]:
    """(id, name, graph) of the default workflow; the built-in file before the DB sync."""
    try:
        row = workflow_repo.get_default()
    except LookupError:
        wf = load_default_workflow()
        return None, wf.name, wf
    return row.id, row.name, Workflow.model_validate_json(row.graph_json)


@app.get("/api/config")
async def public_config():
    """Effective settings of the default workflow: a param set on the workflow
    wins; an unset param reports the env setting it inherits."""
    settings = get_settings()
    workflow_id, workflow_name, wf = _default_workflow()

    def param(node_type: str, name: str, absent=None):
        return effective_node_param(wf, node_type, name, absent=absent)

    vision_enabled = bool(param("vision_qa", "enabled", absent=False))
    math_enabled = bool(param("math_check", "enabled", absent=False))
    spec_mode = any(n.type == "spec_coder" for n in wf.nodes)
    raw_mode = any(n.type == "raw_coder" for n in wf.nodes)
    coder_type = "spec_coder" if spec_mode else "raw_coder"
    voice_model, voice = speech_model_and_voice(settings, param("voiceover", "voice"))
    return {
        "workflow": {"id": workflow_id, "name": workflow_name},
        "models": {
            "planner": param("writer", "model") or settings.planner_model,
            "coder": param(coder_type, "model") or settings.coder_model,
            "fixer": param("fixer", "model") or settings.fixer_model,
            "fallback": settings.fallback_model,
            "vision": settings.vision_model if vision_enabled else None,
        },
        "tts": {
            "enabled": bool(param("voiceover", "enabled", absent=False)),
            "provider": settings.tts_provider,
            "model": voice_model,
            "voice": voice,
            "fallback": "muted animation with burned-in captions",
        },
        "codegen_mode": "spec" if spec_mode else ("raw" if raw_mode else settings.codegen_mode),
        "sequential_scenes": settings.sequential_scenes,
        "math_expert": {
            "enabled": math_enabled,
            "max_attempts": settings.math_expert_max_attempts,
            "model": settings.math_expert_model
            or settings.premium_model
            or settings.fixer_model,
        },
        "vision": {
            "enabled": vision_enabled,
            "frames": settings.vision_max_frames,
            "width": settings.vision_frame_width,
            "fallback": settings.vision_model_fallback,
            "fallback_vision_capable": settings.vision_model_fallback_vision_capable,
        },
    }


@app.get("/api/scenes/{scene_id}/video")
async def scene_video(scene_id: str):
    scene = scene_repo.get(scene_id)
    if scene is None or scene.status != "ready" or not scene.video_path:
        raise HTTPException(404, "Scene video not ready")
    path = resolve_stored(scene.video_path)
    if path is None or not path.exists():
        raise HTTPException(404, "Scene video file missing")
    return FileResponse(path, media_type="video/mp4", filename=f"scene_{scene.idx}.mp4")


@app.get("/api/videos/{project_id}")
async def video(project_id: str):
    project = project_repo.get(project_id)
    if (
        project is None
        or project.status != "ready"
        or not project.final_video_path
        or not production_service.project_artifacts_ready(project_id)
    ):
        raise HTTPException(404, "Video not ready")
    path = resolve_stored(project.final_video_path)
    if path is None or not path.exists():
        raise HTTPException(404, "Video not ready")
    return FileResponse(path, media_type="video/mp4", filename="animind.mp4")


# ---------------------------------------------------------------- chat


@app.get("/api/projects/{project_id}/messages", response_model=list[MessageOut])
async def get_messages(project_id: str):
    if project_repo.get(project_id) is None:
        raise HTTPException(404, "Project not found")
    msgs = message_repo.list_for_project(project_id)
    return [MessageOut(**m.to_dict()) for m in msgs]


@app.post("/api/projects/{project_id}/messages", response_model=MessageOut)
async def send_message(project_id: str, req: MessageCreate):
    project = project_repo.get(project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    # Persist the user message, then start a fresh production run. A newer
    # message supersedes any job still running on this or any other project.
    message_repo.create(project_id=project_id, role="user", content=req.content)
    await job_manager.run_exclusive(
        project_id, production_service.produce_project(project_id)
    )
    # Return the user message; assistant messages are added during pipeline
    msgs = message_repo.list_for_project(project_id)
    return MessageOut(**msgs[-1].to_dict())
