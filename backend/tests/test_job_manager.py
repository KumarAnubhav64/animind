"""One-job-at-a-time coordinator tests (headless: no DB, no network)."""

import asyncio

import pytest

import app.services.job_manager as jm


def _patch_side_effects(monkeypatch, markers):
    def fake_update(project_id, **kwargs):
        markers.setdefault("updates", []).append(
            (project_id, kwargs.get("status"), kwargs.get("error"))
        )

    async def fake_publish(project_id, event):
        markers.setdefault("events", []).append(
            (project_id, event.get("status"), event.get("error"))
        )

    monkeypatch.setattr(jm.project_repo, "update", fake_update)
    monkeypatch.setattr(
        jm.scene_repo, "reset_in_flight",
        lambda project_id=None: markers.setdefault("reset", []).append(project_id) or 0,
    )
    monkeypatch.setattr(jm, "publish", fake_publish)


def _async_main(coro):
    asyncio.run(coro)


def test_new_job_supersedes_a_running_job_on_another_project(monkeypatch):
    markers = {}
    _patch_side_effects(monkeypatch, markers)

    async def main():
        finished = []
        gate = asyncio.Event()

        async def work(label: str, release: asyncio.Event):
            await release.wait()
            finished.append(label)

        await jm.run_exclusive("A", work("A", gate))
        assert jm.active_project() == "A"
        assert jm.is_busy("A")
        assert not jm.is_busy("B")

        # Requesting B purges A before B starts.
        await jm.run_exclusive("B", work("B", gate))
        assert jm.active_project() == "B"
        assert not jm.is_busy("A")
        assert jm.is_busy("B")

        gate.set()
        await asyncio.sleep(0.05)
        assert finished == ["B"]

    _async_main(main())

    # Superseded project A was tombstoned back to a runnable interrupted state.
    statuses = {pid: status for pid, status, _ in markers["updates"]}
    assert statuses["A"] == "drafting"
    assert ("A", "failed", "Interrupted by a newer job request") in markers["events"]
    assert markers.get("reset")


def test_duplicate_request_on_same_project_reruns_cleanly(monkeypatch):
    markers = {}
    _patch_side_effects(monkeypatch, markers)

    async def main():
        finished = []
        gate = asyncio.Event()

        async def work(release: asyncio.Event):
            await release.wait()
            finished.append(True)

        await jm.run_exclusive("A", work(gate))
        # A second request for the same project purges its own earlier run.
        await jm.run_exclusive("A", work(gate))
        gate.set()
        await asyncio.sleep(0.05)
        assert finished == [True]  # only the newest run actually completes

    _async_main(main())

    # A re-run of the same project needs no tombstone: the new run owns it.
    assert markers.get("updates") is None
    assert markers.get("events") is None


def test_slot_is_free_after_job_completes(monkeypatch):
    markers = {}
    _patch_side_effects(monkeypatch, markers)

    async def main():
        async def work():
            return None

        assert jm.active_project() is None
        await jm.run_exclusive("A", work())
        assert jm.active_project() is None
        assert not jm.is_busy("A")
        await asyncio.sleep(0)

    _async_main(main())


def test_active_project_none_when_no_job():
    assert jm.active_project() is None
    assert not jm.is_busy("whatever")


def test_later_request_wins_when_called_concurrently(monkeypatch):
    markers = {}
    _patch_side_effects(monkeypatch, markers)

    async def main():
        finished = []
        release = asyncio.Event()

        async def work(label: str):
            await release.wait()
            finished.append(label)

        # Fire two requests "simultaneously": the lock serializes them and the
        # last one wins (it purges the one started by the first).
        await asyncio.gather(
            jm.run_exclusive("A", work("A")),
            jm.run_exclusive("B", work("B")),
        )
        release.set()
        await asyncio.sleep(0.05)
        assert finished == ["B"]
        assert not jm.is_busy("A")
        assert not jm.is_busy("B")

    _async_main(main())

    statuses = {pid: status for pid, status, _ in markers.get("updates", [])}
    assert statuses.get("A") == "drafting"
