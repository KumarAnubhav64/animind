"""One production job at a time.

AniMind is single-user today, so at most one background production pipeline may
run at any moment. A newer request supersedes (purges) whichever job is running
— even on a different project — by cancelling it and tombstoning its project as
interrupted so the UI settles and the user can simply run again. Scene edits to
the project that is currently being produced are still refused (HTTP 409) so
the user cannot corrupt an in-flight pipeline.
"""

import asyncio
import logging

from app.db.repositories import project_repo, scene_repo
from app.pipeline.events import publish

logger = logging.getLogger("animind.jobs")

_active: asyncio.Task | None = None
_active_project: str | None = None
_lock = asyncio.Lock()
_PURGE_WAIT = 10.0


def active_project() -> str | None:
    """Project id currently being produced, or None when idle."""
    return _active_project if (_active and not _active.done()) else None


def is_busy(project_id: str) -> bool:
    """True while this exact project has a job in flight."""
    return active_project() == project_id


def _clear(task: asyncio.Task) -> None:
    global _active, _active_project
    if _active is task:
        _active = None
        _active_project = None


async def _mark_interrupted(project_id: str) -> None:
    """Return a superseded project to a runnable state and end its SSE stream."""
    try:
        scene_repo.reset_in_flight(project_id)
        project_repo.update(
            project_id,
            status="drafting",
            error=(
                "Interrupted: a newer job request replaced this run. "
                "Press Render to run it again."
            ),
        )
        await publish(
            project_id,
            {
                "type": "project",
                "status": "failed",
                "error": "Interrupted by a newer job request",
            },
        )
    except Exception:  # noqa: BLE001
        logger.exception("could not mark project %s interrupted", project_id)


async def _run_guarded(project_id: str, coro):
    try:
        await coro
    except asyncio.CancelledError:
        # A cancelled job only tombstones itself when it was superseded by a
        # different project's job (the slot has already moved on). When it was
        # cancelled in favour of a fresh run of the SAME project, the new run
        # controls that project's state, so do nothing.
        if active_project() != project_id:
            await _mark_interrupted(project_id)
        raise


async def run_exclusive(project_id: str, coro) -> None:
    """Cancel whatever job is running, then run ``coro`` as the only job.

    Safe to call concurrently: requests serialize, and a later request purges
    the job started by an earlier one (newest request wins). The body runs
    under a shield so an HTTP client disconnecting mid-purge cannot strand the
    pipeline in a half-cancelled state.
    """
    await asyncio.shield(_run_exclusive(project_id, coro))


async def _run_exclusive(project_id: str, coro) -> None:
    global _active, _active_project
    async with _lock:
        old, old_project = _active, _active_project
        if old is not None and not old.done():
            old.cancel()
            try:
                await asyncio.wait_for(asyncio.shield(old), timeout=_PURGE_WAIT)
            except asyncio.TimeoutError:
                logger.warning(
                    "job for project %s ignored cancellation for %.0fs; starting %s",
                    old_project,
                    _PURGE_WAIT,
                    project_id,
                )
            except asyncio.CancelledError:
                pass
        # A superseded job that stopped cleanly (or never acknowledged the
        # cancel within the wait) needs its project tombstoned now. Jobs that
        # only die later, once the new job already owns the slot, tombstone
        # themselves in ``_run_guarded``.
        if (
            old is not None
            and old.done()
            and old_project is not None
            and old_project != project_id
        ):
            await _mark_interrupted(old_project)
        task = asyncio.create_task(_run_guarded(project_id, coro))
        task.add_done_callback(_clear)
        _active = task
        _active_project = project_id
        # Give the task one loop tick so it starts executing. A purge issued a
        # moment later then cancels a task that has actually begun, instead of
        # abandoning a never-started coroutine.
        await asyncio.sleep(0)
