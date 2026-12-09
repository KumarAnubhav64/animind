"""Shared helpers for scene node modules (not a node type)."""
from __future__ import annotations

from pathlib import Path

from app.workflow.types import NodeContext, ParamSpec

MODEL_PARAM = lambda key: ParamSpec(name="model", type="str", default=None, label="Model", settings_key=key)  # noqa: E731
PROMPT_PARAM = lambda key: ParamSpec(  # noqa: E731
    name="system_prompt", type="text", default=None, label="System prompt", prompt_key=key
)


def runs_dir(ctx: NodeContext) -> Path | None:
    if ctx.workdir is None:
        return None
    d = Path(ctx.workdir) / "runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_run_file(ctx: NodeContext, suffix: str, text: str | None) -> str | None:
    """Write runs/<graph_node_id>-<visit><suffix>; None when no workdir or no text."""
    d = runs_dir(ctx)
    if d is None or not text:
        return None
    path = d / f"{ctx.graph_node_id}-{ctx.visit}{suffix}"
    path.write_text(text, encoding="utf-8")
    return str(path)


def code_artifacts(merged: dict, ctx: NodeContext) -> dict[str, str]:
    p = write_run_file(ctx, ".py", merged.get("code"))
    return {"code": p} if p else {}
