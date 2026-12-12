"""Production service: async pipeline over scenes (produce, regenerate, stitch)."""

import asyncio
import json
import logging
import os
import uuid
from collections.abc import Awaitable
from pathlib import Path

from app.config import get_settings
from app.db.models import Scene
from app.db.repositories import message_repo, project_repo, scene_repo
from app.pipeline.events import publish
from app.pipeline.video import stitch_scenes
from app.services.storyboard_service import for_each_scene_params
from app.storage import media_root, project_dir, resolve_stored, to_stored
from app.workflow.registry import get_node_type, load_builtin_nodes
from app.workflow.runner import run_scene_workflow
from app.workflow.store import effective_node_param, load_default_workflow, snapshot_for
from app.workflow.types import Workflow

logger = logging.getLogger("animind.production")


async def _publish_scene_status(
    project_id: str, scene_id: str, status: str, extra: dict | None = None
):
    event = {"type": "scene", "scene_id": scene_id, "status": status}
    if extra:
        event.update(extra)
    await publish(project_id, event)


def _project_media_dir(project_id: str) -> Path:
    return project_dir(project_id)


def _final_path(project_id: str) -> Path:
    return _project_media_dir(project_id) / "final_video.mp4"


def _discard_final(project_id: str):
    _final_path(project_id).unlink(missing_ok=True)


def _scene_delivered(scene: Scene) -> bool:
    """A finished scene whose code and video are still on disk."""
    return (
        scene.status == "ready"
        and bool((scene.manim_code or "").strip())
        and (path := resolve_stored(scene.video_path)) is not None
        and path.is_file()
        and path.stat().st_size >= 1024
    )


def project_artifacts_ready(project_id: str) -> bool:
    scenes = scene_repo.list_for_project(project_id)
    return bool(scenes) and all(_scene_delivered(scene) for scene in scenes)


def _resume_index(scenes: list[Scene]) -> int:
    """First scene that still needs production; earlier finished scenes are kept."""
    for scene in sorted(scenes, key=lambda item: item.idx):
        if not _scene_delivered(scene):
            return scene.idx
    return max((scene.idx for scene in scenes), default=-1) + 1


def reconcile_ready_projects():
    """Startup repair: nothing is running yet, so in-flight state is stale."""
    from app.services.media_cleanup import sweep_temp_artifacts

    scene_repo.reset_in_flight()
    for project in project_repo.list():
        if project.status in ("producing", "stitching"):
            # A crashed/restarted server can strand a project mid-production.
            # Since nothing is running anymore, return it to a runnable state.
            project_repo.update(
                project.id,
                status="drafting",
                error="Interrupted by a service restart; press Render to resume.",
                final_video_path=None,
            )
            continue
        if project.status == "drafting" and not scene_repo.list_for_project(project.id):
            project_repo.update(
                project.id,
                status="failed",
                error="Storyboard generation was interrupted by a service restart; create the explainer again.",
            )
            continue
        if project.status != "ready":
            continue
        final_path = resolve_stored(project.final_video_path)
        if project_artifacts_ready(project.id) and final_path and final_path.is_file():
            continue
        project_repo.update(
            project.id,
            status="failed",
            error="Project artifacts are incomplete; produce all scenes again",
            final_video_path=None,
        )
    sweep_temp_artifacts()


def _extract_visual_state(spec_json: str | None) -> str:
    """Extract a structured summary of visible objects from a scene's spec.

    Instead of dumping raw JSON, produces a human-readable inventory like:
        - circle (blue) at left (-3.4, 0.0)
        - equation A = πr² (purple) at bottom
    This gives the next scene's spec coder a clear picture of what exists.
    """
    if not spec_json:
        return ""
    try:
        from app.schemas.spec import SceneSpec
        spec = SceneSpec.model_validate_json(spec_json)
    except Exception:  # noqa: BLE001
        return ""

    alive: dict[str, dict] = {}  # id -> {op, color, position, text/tex}
    for beat in spec.beats:
        for a in beat.actions:
            if a.op == "remove":
                target = (a.target or "").lower()
                if target == "all":
                    alive.clear()
                elif target in alive:
                    del alive[target]
            elif a.op.startswith("add_") and a.id:
                pos = ""
                if a.at and len(a.at) >= 2:
                    pos = f"at ({a.at[0]:.1f}, {a.at[1]:.1f})"
                elif a.region:
                    pos = f"in {a.region}"
                desc = {
                    "op": a.op.replace("add_", ""),
                    "color": a.color or "default",
                    "pos": pos,
                }
                if a.text:
                    desc["text"] = a.text[:40]
                if a.tex:
                    desc["tex"] = a.tex[:40]
                if a.expr:
                    desc["expr"] = a.expr[:30]
                alive[a.id] = desc
            elif a.op == "transform" and a.id and a.id in alive:
                if a.text:
                    alive[a.id]["text"] = a.text[:40]
                if a.tex:
                    alive[a.id]["tex"] = a.tex[:40]

    if not alive:
        return "Scene ends with a clean slate (all objects removed)."
    lines = []
    for oid, info in alive.items():
        parts = [f"{info['op']} '{oid}'"]
        if info["color"] != "default":
            parts.append(f"({info['color']})")
        if info["pos"]:
            parts.append(info["pos"])
        if "text" in info:
            parts.append(f'text="{info["text"]}"')
        if "tex" in info:
            parts.append(f'tex="{info["tex"]}"')
        if "expr" in info:
            parts.append(f'expr={info["expr"]}')
        lines.append("- " + " ".join(parts))
    return "\n".join(lines)


def _continuity_context(scene: Scene) -> str:
    """Compact, truthful summary of the candidate that was actually delivered."""
    visual_state = _extract_visual_state(scene.spec_json)
    # Extract a brief conceptual summary from narration (first 1-2 sentences)
    narration = (scene.narration or "").strip()
    concept = ""
    if narration:
        # Take first two sentences as the conceptual summary
        sentences = []
        for sent in narration.replace("? ", ". ").replace("! ", ". ").split(". "):
            sent = sent.strip().rstrip(".")
            if sent:
                sentences.append(sent)
            if len(sentences) >= 2:
                break
        concept = ". ".join(sentences) + "." if sentences else narration[:120]

    parts = [f"Scene {scene.idx + 1} ({scene.title}):"]
    if concept:
        parts.append(f"Concept: {concept}")
    if visual_state:
        parts.append(f"Visual state at end:\n{visual_state}")
    else:
        parts.append(f"Visual description: {scene.visual_description or 'none'}")
    return "\n".join(parts)


async def _prior_scene_context(project_id: str, before_idx: int) -> str:
    """Summarize prior scenes into a compact continuity context.

    Uses an LLM summarizer to compress the text to ~1/3 of original length,
    falling back to simple truncation if the summarizer fails.
    """
    from app.agents.summarizer import summarize

    prior = [
        scene
        for scene in scene_repo.list_for_project(project_id)
        if scene.idx < before_idx and scene.status == "ready"
    ]
    if not prior:
        return ""
    parts = [_continuity_context(scene) for scene in prior]
    joined = "\n\n".join(parts)
    if len(joined) <= 1500:
        return joined
    return await summarize(joined, max_chars=1500)


def _compact_spec(spec_json: str, max_chars: int = 2600) -> str:
    """Re-serialize a scene spec as compact single-line JSON, truncated safely."""
    spec_json = (spec_json or "").strip()
    if not spec_json:
        return ""
    try:
        from app.schemas.spec import SceneSpec

        compact = SceneSpec.model_validate_json(spec_json).model_dump_json()
    except Exception:  # noqa: BLE001
        compact = spec_json.replace("\n", " ").replace("\r", " ")
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 60] + "\n…[spec truncated for token budget]"


def _recent_specs_text(
    scenes: list, window: int = 2, max_spec_chars: int = 2600
) -> str:
    """Raw spec_json of the last `window` scenes (by idx) that carry a spec.

    Pure helper so it is testable without a database. Returns a labeled block
    per scene, oldest first, that the next scene's generator can continue from.
    """
    with_spec = [s for s in scenes if s.spec_json]
    if not with_spec:
        return ""
    ordered = sorted(with_spec, key=lambda s: s.idx)
    blocks = []
    for s in ordered[-window:]:
        spec = _compact_spec(s.spec_json, max_spec_chars)
        blocks.append(f'Scene {s.idx + 1} — "{s.title}" (spec JSON):\n{spec}')
    return "\n\n".join(blocks)


def _recent_specs_context(project_id: str, before_idx: int, window: int = 2) -> str:
    """Raw specs of the delivered scenes right before `before_idx`, for the next
    scene's generator to continue from."""
    prior = [
        scene
        for scene in scene_repo.list_for_project(project_id)
        if scene.idx < before_idx and scene.status == "ready"
    ]
    return _recent_specs_text(prior, window=window)


def _reset_scene(scene: Scene):
    scene_repo.update(
        scene.id,
        status="pending",
        error=None,
        manim_code=None,
        video_path=None,
        audio_path=None,
        duration_s=None,
        attempts=0,
        spec_json=None,
    )


def _reset_scenes(scenes: list[Scene], from_idx: int = 0):
    for scene in scenes:
        if scene.idx >= from_idx:
            _reset_scene(scene)


def _workflow_for_project(project_id: str) -> Workflow:
    """The workflow snapshot a project runs with (built-in default for legacy projects)."""
    project = project_repo.get(project_id)
    if project is None:
        return load_default_workflow()
    return snapshot_for(project)


async def _produce_sequential(
    scenes: list[Scene],
    start_idx: int = 0,
    workflow: Workflow | None = None,
    scene_timeout: float | None = None,
) -> dict[int, bool]:
    """Produce a suffix in order, carrying only delivered prior scenes forward."""
    from app.agents.summarizer import summarize

    if workflow is None and scenes:
        workflow = _workflow_for_project(scenes[0].project_id)
    stop_on_failure = bool(workflow is None or for_each_scene_params(workflow)["stop_on_failure"])
    results: dict[int, bool] = {}
    context_parts: list[str] = []
    spec_window = get_settings().continuity_recent_specs
    for scene in scenes:
        if scene.idx < start_idx:
            fresh = scene_repo.get(scene.id)
            results[scene.idx] = bool(fresh and fresh.status == "ready")
            if not results[scene.idx]:
                continue
            context_parts.append(_continuity_context(fresh))
            continue
        context_raw = "\n\n".join(context_parts)
        # Compress the accumulated context so later scenes don't blow the budget
        context = await summarize(context_raw, max_chars=1500) if len(context_raw) > 1500 else context_raw
        # Raw specs of the last delivered scenes: the generator continues from these.
        recent_specs = _recent_specs_context(scene.project_id, scene.idx, window=spec_window)
        production = produce_scene(scene, context=context, recent_specs=recent_specs, workflow=workflow)
        ok = await _produce_with_deadline(scene, production, scene_timeout)
        results[scene.idx] = ok
        fresh = scene_repo.get(scene.id)
        if ok and fresh and fresh.status == "ready":
            context_parts.append(_continuity_context(fresh))
        elif not ok and stop_on_failure:
            # Later scenes cannot form a valid final video without this scene;
            # stop here to avoid spending more free-tier calls on a broken run.
            for remaining in scenes:
                if remaining.idx > scene.idx:
                    results[remaining.idx] = False
            break
    return results


def _voiceover_enabled(wf: Workflow | None, project_id: str) -> bool:
    """Effective voiceover ``enabled`` of the workflow the scene will run (the
    project snapshot when ``wf`` is None); the env setting when unresolved."""
    value = None
    try:
        if wf is None:
            project = project_repo.get(project_id)
            wf = snapshot_for(project) if project is not None else load_default_workflow()
        value = effective_node_param(wf, "voiceover", "enabled", absent=False)
    except Exception:  # noqa: BLE001 - the scene run below reports a broken snapshot
        logger.warning("could not resolve voiceover for project %s", project_id, exc_info=True)
    return get_settings().tts_enabled if value is None else bool(value)


async def produce_scene(
    scene: Scene, context: str = "", recent_specs: str = "", workflow: Workflow | None = None
) -> bool:
    """Run the workflow's scene graph for one scene and persist results."""
    _reset_scene(scene)
    wf: Workflow | None = workflow
    first_status = "tts" if _voiceover_enabled(wf, scene.project_id) else "coding"
    scene_repo.update(scene.id, status=first_status)
    await _publish_scene_status(scene.project_id, scene.id, first_status)

    async def on_update(event: dict):
        graph_node_id = event["graph_node_id"]
        update = event.get("update") or {}
        node_type = _node_type_of(wf, graph_node_id)
        node = (node_type.legacy_name if node_type else None) or graph_node_id
        agent = (node_type.agent_label if node_type else None) or node
        details = {}
        for key in ("error", "attempts", "duration_s", "qa_attempts", "qa_warning", "qa_issues", "math_fixed", "math_issues"):
            if key in update and update[key] is not None:
                details[key] = update[key]
        await publish(
            scene.project_id,
            {
                "type": "workflow",
                "scene_id": scene.id,
                "scene_idx": scene.idx,
                "agent": agent,
                "node": node,
                "graph_node_id": graph_node_id,
                "visit": (update.get("visits") or {}).get(graph_node_id),
                "branch": (update.get("branches") or {}).get(graph_node_id),
                "message": _workflow_message(node, update),
                "details": details,
            },
        )

    try:
        project = project_repo.get(scene.project_id)
        project_topic = project.topic if project else ""
        if wf is None:
            wf = snapshot_for(project) if project is not None else load_default_workflow()
        result = await run_scene_workflow(
            wf,
            scene,
            context=context,
            project_topic=project_topic,
            recent_specs=recent_specs,
            on_update=on_update,
        )
    except Exception as e:  # noqa: BLE001
        logger.exception("scene %s crashed", scene.id)
        result = {
            "status": "failed",
            "manim_code": None,
            "video_path": None,
            "audio_path": None,
            "duration_s": None,
            "attempts": 0,
            "error": f"{type(e).__name__}: {e}",
            "spec_json": None,
        }

    scene_repo.update(
        scene.id,
        status=result["status"],
        manim_code=result["manim_code"],
        video_path=to_stored(result["video_path"]),
        audio_path=to_stored(result["audio_path"]),
        duration_s=result["duration_s"],
        attempts=result["attempts"],
        spec_json=result.get("spec_json"),
        treatment_md=result.get("treatment_md"),
        error=(result["error"] or "")[:2000] or None,
        qa_warning=result.get("qa_warning"),
    )
    await _publish_scene_status(
        scene.project_id,
        scene.id,
        result["status"],
        {"attempts": result["attempts"], "error": result["error"]},
    )
    if result["status"] == "ready" and result["video_path"]:
        from app.services.media_cleanup import prune_scene_intermediates

        try:
            prune_scene_intermediates(Path(result["video_path"]).parent)
        except OSError:
            logger.warning("could not prune intermediates for scene %s", scene.id, exc_info=True)
    return result["status"] == "ready"


def _node_type_of(wf: Workflow | None, graph_node_id: str):
    """Node type class for a graph node id in ``wf`` (None when unknown)."""
    if wf is None:
        return None
    try:
        load_builtin_nodes()
        return get_node_type(wf.node(graph_node_id).type)
    except KeyError:
        return None


def _workflow_message(node: str, update: dict) -> str:
    messages = {
        "tts": "Preparing narration audio and measuring its duration.",
        "specgen": "Planning declarative beats, objects, and visual layout.",
        "mathcheck": "A subject expert is verifying every formula, number, and axis range against the narration.",
        "codegen": "Writing a Manim scene from the narration and visual intent.",
        "fallback_codegen": "The spec path was not usable, so raw code generation is taking over.",
        "fix": "Repairing the candidate using the render or visual-QA feedback.",
        "render": "Rendering the candidate in Manim Community Edition.",
        "merge": "Merging animation with voiceover or burned-in captions.",
        "critique": "Checking opening, middle, and closing frames for cutoff, overlap, and relevance.",
        "accept": "Candidate accepted and stored as the scene video.",
        "fail": "Scene could not produce a valid candidate within its retry budget.",
    }
    message = messages.get(node, "Working on the scene.")
    if node == "mathcheck" and update.get("math_fixed"):
        message += " Corrections applied to the scene spec and recompiled."
    if node == "critique" and update.get("qa_warning"):
        message = f"Visual QA was skipped: {update['qa_warning']}."
    error = update.get("error")
    return f"{message} {error}" if error else message


async def _wait_for_storyboard(project_id: str, timeout_s: float = 900.0) -> list[Scene]:
    """Block until the background storyboard task has written this project's
    scenes. Storyboard generation starts at project creation; producing before
    it finishes used to race ahead with zero scenes and fail at restitch with
    a confusing 'Cannot publish final video' error. Raises when the storyboard
    itself failed or the wait times out."""
    deadline = asyncio.get_event_loop().time() + timeout_s
    announced = False
    while asyncio.get_event_loop().time() < deadline:
        scenes = sorted(scene_repo.list_for_project(project_id), key=lambda s: s.idx)
        if scenes:
            return scenes
        project = project_repo.get(project_id)
        if project is None:
            raise RuntimeError(f"project {project_id} not found")
        if project.status == "failed":
            raise RuntimeError(
                f"storyboard failed: {project.error or 'unknown error'}"
            )
        if not announced:
            announced = True
            await publish(
                project_id,
                {
                    "type": "workflow",
                    "agent": "Orchestrator",
                    "node": "wait_storyboard",
                    "message": "Waiting for the storyboard to finish planning scenes...",
                    "details": {},
                },
            )
        await asyncio.sleep(1.0)
    raise RuntimeError(
        "timed out waiting for the storyboard to finish planning scenes"
    )


async def _produce_with_deadline(
    scene: Scene,
    production: Awaitable[bool],
    timeout: float | None,
) -> bool:
    if timeout is None:
        return await production
    deadline = asyncio.timeout(timeout)
    try:
        async with deadline:
            return await production
    except TimeoutError:
        if not deadline.expired():
            raise
        error = "scene timeout"
        scene_repo.update(scene.id, status="failed", error=error)
        await _publish_scene_status(scene.project_id, scene.id, "failed", {"error": error})
        return False


async def produce_project(project_id: str, *, scene_timeout: float | None = None):
    """Produce all scenes, then stitch. Sequential mode rolls each finished
    scene's spec forward as context so later scenes stay consistent."""
    settings = get_settings()
    try:
        project = project_repo.get(project_id)
        if project is not None and project.status == "failed" and not scene_repo.list_for_project(project_id):
            raise RuntimeError(f"storyboard failed: {project.error or 'unknown error'}")
        _discard_final(project_id)
        project_repo.update(
            project_id,
            status="producing",
            error=None,
            final_video_path=None,
        )
        await publish(project_id, {"type": "project", "status": "producing"})

        scenes = await _wait_for_storyboard(project_id)
        # Resume: keep finished scenes before the first unfinished one, so a
        # failure in scene 2 does not cost scene 1 again.
        start_idx = _resume_index(scenes)
        if start_idx > 0:
            await publish(project_id, {"type": "workflow", "agent": "Producer", "node": "resume",
                                       "message": f"Keeping {start_idx} finished scene(s); resuming at scene {start_idx + 1}.",
                                       "details": {"start_idx": start_idx}})
        _reset_scenes(scenes, start_idx)

        if settings.sequential_scenes:
            if scene_timeout is None:
                results = await _produce_sequential(scenes, start_idx=start_idx)
            else:
                results = await _produce_sequential(scenes, start_idx=start_idx, scene_timeout=scene_timeout)
            if not all(results.get(scene.idx, False) for scene in scenes):
                failed = [
                    str(scene.idx + 1)
                    for scene in scenes
                    if not results.get(scene.idx, False)
                ]
                raise RuntimeError(f"Scene production failed: {', '.join(failed)}")
        else:
            sem = asyncio.Semaphore(settings.max_parallel_scenes)
            workflow = _workflow_for_project(project_id)

            async def worker(scene: Scene) -> bool:
                async with sem:
                    return await _produce_with_deadline(
                        scene, produce_scene(scene, workflow=workflow), scene_timeout
                    )

            async def keep_or_produce(scene: Scene) -> bool:
                return True if scene.idx < start_idx else await worker(scene)

            results = await asyncio.gather(*(keep_or_produce(s) for s in scenes))
            if not all(results):
                failed = [str(scene.idx + 1) for scene, ok in zip(scenes, results) if not ok]
                raise RuntimeError(f"Scene production failed: {', '.join(failed)}")

        await restitch(project_id)
    except Exception as e:  # noqa: BLE001
        logger.exception("project %s failed", project_id)
        _discard_final(project_id)
        project_repo.update(
            project_id,
            status="failed",
            error=str(e)[:2000],
            final_video_path=None,
        )
        await publish(project_id, {"type": "project", "status": "failed", "error": str(e)})


async def regenerate_scene(project_id: str, scene_id: str):
    try:
        scene = scene_repo.get(scene_id)
        if scene is None:
            return
        _discard_final(project_id)
        project_repo.update(
            project_id,
            status="producing",
            error=None,
            final_video_path=None,
        )
        await publish(project_id, {"type": "project", "status": "producing"})
        scenes = sorted(scene_repo.list_for_project(project_id), key=lambda s: s.idx)
        _reset_scenes(scenes, scene.idx)
        workflow = _workflow_for_project(project_id)
        results = await _produce_sequential(scenes, start_idx=scene.idx, workflow=workflow)
        suffix = [item for item in scenes if item.idx >= scene.idx]
        if suffix and all(results.get(item.idx, False) for item in suffix):
            await restitch(project_id)
        else:
            failed = [
                str(item.idx + 1)
                for item in suffix
                if not results.get(item.idx, False)
            ]
            error = f"Scene regeneration failed: {', '.join(failed) or scene.idx + 1}"
            project_repo.update(
                project_id,
                status="failed",
                error=error,
                final_video_path=None,
            )
            await publish(
                project_id,
                {"type": "project", "status": "failed", "error": error},
            )
    except Exception as e:  # noqa: BLE001
        logger.exception("regenerate %s failed", scene_id)
        _discard_final(project_id)
        # Only mark the scene as failed if it doesn't already have a video.
        # A restitch failure after successful scene production should not
        # destroy the scene's work — the user can retry the stitch later.
        existing = scene_repo.get(scene_id)
        if existing is None or not existing.video_path:
            scene_repo.update(scene_id, status="failed", error=str(e)[:2000])
        project_repo.update(
            project_id,
            status="failed",
            error=str(e)[:2000],
            final_video_path=None,
        )
        await publish(
            project_id,
            {"type": "project", "status": "failed", "error": str(e)},
        )


async def _branding(project_id: str) -> dict[str, str | None]:
    """Intro, thank-you ending and watermark for the final video (see app/pipeline/branding)."""
    if not get_settings().branding:
        return {}
    from app.pipeline.branding import WATERMARK_PNG, brand_clips

    project = project_repo.get(project_id)
    intro, outro = await brand_clips(
        (project.title or project.topic) if project else "", _project_media_dir(project_id) / "branding",
        media_root() / "_branding",
    )
    return {
        "intro": str(intro) if intro else None,
        "outro": str(outro) if outro else None,
        "watermark": str(WATERMARK_PNG) if WATERMARK_PNG.is_file() else None,
    }


async def restitch(project_id: str):
    scenes = scene_repo.list_for_project(project_id)
    if not project_artifacts_ready(project_id):
        raise RuntimeError("Cannot publish final video until every scene is ready")
    out = _final_path(project_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary_out = out.with_name(f".final-{uuid.uuid4().hex}.mp4")
    project_repo.update(project_id, status="stitching")
    await publish(project_id, {"type": "project", "status": "stitching"})
    try:
        branding = await _branding(project_id)
        await stitch_scenes(
            [str(resolve_stored(s.video_path)) for s in scenes], temporary_out, **branding,
        )
        if not temporary_out.is_file() or temporary_out.stat().st_size < 1024:
            raise RuntimeError("stitcher produced an empty final video")
        os.replace(temporary_out, out)
        project_repo.update(
            project_id, status="ready", final_video_path=to_stored(out), error=None
        )
        # Save completion message with final video
        message_repo.create(
            project_id=project_id,
            role="assistant",
            content=(
                f"Your explainer video is complete! "
                f"{len(scenes)} scenes stitched together into a final video. "
                "You can download it below."
            ),
            video_path=to_stored(out),
        )
    finally:
        temporary_out.unlink(missing_ok=True)
    await publish(project_id, {"type": "project", "status": "ready"})
