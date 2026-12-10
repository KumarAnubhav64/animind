import asyncio
import subprocess
import sys

import pytest

from app.pipeline import renderer

CODE = """from manim import *

class VideoScene(Scene):
    def construct(self):
        self.play(Write(Text("hi")))
        self.wait(1)
"""


@pytest.mark.parametrize("cancel", [False, True])
def test_render_reaps_stalled_child(tmp_path, monkeypatch, cancel):
    spawn = subprocess.Popen
    started = asyncio.Event()
    children = []

    def fake_spawn(_cmd, **kwargs):
        proc = spawn([sys.executable, "-c", "import time; time.sleep(60)"], **kwargs)
        children.append(proc)
        started.set()
        return proc

    monkeypatch.setattr(renderer.subprocess, "Popen", fake_spawn)
    monkeypatch.setattr(renderer, "RENDER_TIMEOUT_S", 2 if cancel else 0.2)
    monkeypatch.setattr(renderer, "REAP_TIMEOUT_S", 1)

    async def run():
        task = asyncio.create_task(renderer.render_manim(CODE, tmp_path / "w", tmp_path / "m"))
        if cancel:
            await asyncio.wait_for(started.wait(), 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 2)
        else:
            ok, error, video = await asyncio.wait_for(task, 3)
            assert not ok and "timed out" in error and video is None

    asyncio.run(run())
    assert children[0].poll() is not None
    assert list((tmp_path / "w").glob(".render-*")) == []
