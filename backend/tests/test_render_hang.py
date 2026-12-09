import asyncio

from app.pipeline import renderer

CODE = """from manim import *

class VideoScene(Scene):
    def construct(self):
        self.play(Write(Text("hi")))
        self.wait(1)
"""


class _HungProc:
    """A child whose exit notification asyncio never delivers."""

    pid = 99999999
    returncode = None

    def __init__(self):
        self.killed = False

    async def communicate(self):
        await asyncio.Event().wait()

    async def wait(self):
        await asyncio.Event().wait()

    def kill(self):
        self.killed = True


def test_render_returns_when_child_exit_is_lost(tmp_path, monkeypatch):
    proc = _HungProc()

    async def fake_exec(*args, **kwargs):
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(renderer, "RENDER_TIMEOUT_S", 0.2)
    monkeypatch.setattr(renderer, "REAP_TIMEOUT_S", 0.2)

    async def run():
        return await asyncio.wait_for(
            renderer.render_manim(CODE, tmp_path / "w", tmp_path / "m"), 5
        )

    ok, err, path = asyncio.run(run())
    assert ok is False
    assert "did not report" in err
    assert path is None
    assert proc.killed
