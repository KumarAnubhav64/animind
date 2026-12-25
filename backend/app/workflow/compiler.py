"""Compile a validated workflow into LangGraph graphs (spec 5.5, 5.9).

Two scopes compile to graphs: ``studio`` (from ``topic_input`` up to the
storyboard gate) and ``scene`` (the inner graph of ``for_each_scene``).
Project-scope nodes are orchestrated by the services and never compiled.
"""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel

from app.agents.scene_graph import SceneState
from app.agents.studio_graph import StudioState
from app.config import settings_overlay
from app.pipeline.events import ActiveNodeRun, current_node_run
from app.storage import to_stored
from app.workflow.overrides import prompt_overrides
from app.workflow.registry import Registry, default_registry, load_builtin_nodes
from app.workflow.types import NodeContext, NodeRunRecord, NodeType, RunRecorder, Workflow, WorkflowNode
from app.workflow.validator import ValidationIssue, validate_workflow

RECURSION_LIMIT = 60

SUMMARY_KEYS = (
    "error", "qa_issues", "qa_warning", "attempts", "approved", "issues", "detail",
    "blocking", "warnings", "by_check", "layout_defects", "qa_failures", "check_results",
    "fell_back", "spec_error", "topic_coverage", "student_review", "layout_patch_result", "layout_patch_metrics", "layout_probe_reused",
)
_MAX_TEXT = 2000


class StudioRunState(StudioState, total=False):
    visits: dict[str, int]
    branches: dict[str, str]


class SceneRunState(SceneState, total=False):
    visits: dict[str, int]
    branches: dict[str, str]
    # produced by critique_node; must be channels or LangGraph drops them
    qa_warning: str | None
    qa_issues: list[str]
    # set by spec_coder; render routes errors on the spec path to the fallback coder
    spec_path: bool
    kit_custom: bool  # the kit coder found no kit that draws the brief (Smart: draw freely)
    layout_defects: list[dict]
    layout_check_unlabelled: bool
    layout_warning: str | None
    qa_failures: list[dict]
    best_spec_json: str | None
    best_layout_code: str | None
    best_layout_probe: str | None
    best_layout_check_unlabelled: bool
    best_layout_score: int | None
    best_layout_defects: list[dict]
    best_video_path: str | None
    best_qa_score: float | None
    render_spec_repairs: int
    repair_trigger: str | None
    spec_failed: bool
    kit_slots_only: bool
    safe_kit: bool
    safe_kit_exhausted: bool
    free_tried: bool  # Smart: a failed kit scene was sent to free drawing once
    free_route: str
    kit_draft: dict | None  # a diagram planned with the storyboard (question solver)
    preset: bool


class RunContext(BaseModel):
    project_id: str | None
    scene_id: str | None = None
    workdir: Path | None = None


class WorkflowInvalid(Exception):
    def __init__(self, issues: list[ValidationIssue]) -> None:
        self.issues = issues
        super().__init__("; ".join(i.message for i in issues) or "invalid workflow")


def compile_scope(
    wf: Workflow,
    scope: Literal["studio", "scene"],
    ctx: RunContext,
    recorder: RunRecorder | None = None,
    registry: Registry | None = None,
) -> CompiledStateGraph:
    if recorder is not None and ctx.project_id is None:
        raise ValueError("compile_scope: a recorder needs RunContext.project_id")
    if registry is None:
        load_builtin_nodes()
        registry = default_registry
    issues = validate_workflow(wf, registry)
    if issues:
        raise WorkflowInvalid(issues)

    if scope == "studio":
        entry, members, exits = _studio_scope(wf, registry)
        state_type: type = StudioRunState
    elif scope == "scene":
        entry, members, exits = _scene_scope(wf, registry)
        state_type = SceneRunState
    else:
        raise ValueError(f"Cannot compile scope {scope!r}")

    g = StateGraph(state_type)
    for nid in members:
        node = wf.node(nid)
        g.add_node(nid, _make_node(node, registry.get(node.type), ctx, recorder))
    g.add_edge(START, entry)

    for nid in members:
        cls = registry.get(wf.node(nid).type)
        if not cls.branches:
            g.add_edge(nid, END)
            continue
        targets: dict[str, str] = {}
        for b in cls.branches:
            (edge,) = [e for e in wf.out_edges(nid) if e.source_branch == b]
            if edge.target in exits:
                targets[b] = END
            elif edge.target in members:
                targets[b] = edge.target
            else:  # validator should make this unreachable
                raise WorkflowInvalid([ValidationIssue(
                    code="scope", message=f"{nid}.{b} leaves the {scope} scope", node_id=nid, edge_id=edge.id,
                )])
        if tuple(targets) == ("next",):
            g.add_edge(nid, targets["next"])
        else:
            g.add_conditional_edges(nid, _router(nid), targets)
    return g.compile()


def _studio_scope(wf: Workflow, registry: Registry) -> tuple[str, list[str], set[str]]:
    """Nodes reachable from topic_input without passing the storyboard gate."""
    (entry,) = [n.id for n in wf.nodes if n.type == "topic_input"]
    exits = {n.id for n in wf.nodes if n.type == "storyboard_gate"}
    members = [entry]
    seen = {entry}
    q = deque([entry])
    while q:
        for e in wf.out_edges(q.popleft()):
            t = e.target
            if t in seen or t in exits:
                continue
            seen.add(t)
            if registry.get(wf.node(t).type).scope == "studio":
                members.append(t)
                q.append(t)
    return entry, members, exits


def _scene_scope(wf: Workflow, registry: Registry) -> tuple[str, list[str], set[str]]:
    (group,) = [n.id for n in wf.nodes if n.type == "for_each_scene"]
    (entry,) = [e.target for e in wf.out_edges(group) if e.source_branch == "each"]
    members = [n.id for n in wf.children(group)]
    return entry, members, set()


def _router(nid: str):
    def route(state: dict) -> str:
        return state["branches"][nid]

    route.__name__ = f"route_{nid}"
    return route


def _stored(path: str) -> str:
    """Artifact path as stored in ``node_runs``: relative to the media root like
    every other stored media path; absolute when it lives outside the root."""
    try:
        return to_stored(path) or path
    except ValueError:
        return str(Path(path).resolve())


def _clip(value: Any) -> Any:
    if isinstance(value, str):
        return value[:_MAX_TEXT]
    if isinstance(value, list):
        return [v[:_MAX_TEXT] if isinstance(v, str) else v for v in value]
    return value


def _make_node(node: WorkflowNode, cls: type[NodeType], rctx: RunContext, recorder: RunRecorder | None):
    nid = node.id
    impl = cls()
    params = cls.resolve_params(node.params)
    overrides = cls.settings_overrides(params)
    prompts = cls.prompt_map(params)
    terminal = not cls.branches
    has_enabled = any(s.name == "enabled" for s in cls.params)

    async def record(visit: int, status: str, started: datetime, *, branch: str | None = None,
                     summary: dict | None = None, artifacts: dict | None = None) -> None:
        if recorder is None:
            return
        await recorder(NodeRunRecord(
            project_id=rctx.project_id,  # type: ignore[arg-type]  # compile_scope guarantees it
            scene_id=rctx.scene_id,
            graph_node_id=nid,
            node_type=cls.type,
            visit=visit,
            status=status,  # type: ignore[arg-type]
            branch=branch,
            started_at=started,
            finished_at=None if status == "running" else datetime.now(timezone.utc),
            summary=summary or {},
            artifacts=artifacts or {},
        ))

    async def run_node(state: dict) -> dict:
        visits = dict(state.get("visits") or {})
        branches = dict(state.get("branches") or {})
        visit = visits.get(nid, 0) + 1
        nctx = NodeContext(
            graph_node_id=nid, visit=visit,
            project_id=rctx.project_id, scene_id=rctx.scene_id, workdir=rctx.workdir,
        )
        started = datetime.now(timezone.utc)
        await record(visit, "running", started)
        try:
            token = current_node_run.set(ActiveNodeRun(nid, visit))
            try:
                with settings_overlay(**overrides), prompt_overrides(prompts):
                    update = await impl.run(state, params, nctx) or {}
            finally:
                current_node_run.reset(token)
            merged = {**state, **update}
            # choose_branch and artifacts run outside the settings and prompt overlays.
            branch = None if terminal else impl.choose_branch(merged, params, nctx)
            artifacts = {k: _stored(v) for k, v in impl.artifacts(merged, nctx).items()}
        except asyncio.CancelledError:
            await record(visit, "failed", started, summary={"error": "cancelled"})
            raise
        except Exception as exc:
            await record(visit, "failed", started, summary={"error": str(exc)[:_MAX_TEXT]})
            raise
        # Skipped only on an explicit False: the param, or the env setting an unset
        # (None) param inherits. Read at run time so env changes are honoured.
        status = "skipped" if has_enabled and cls.effective_param(params, "enabled") is False else "done"
        summary = {k: _clip(update[k]) for k in SUMMARY_KEYS if update.get(k) is not None}
        await record(visit, status, started, branch=branch, summary=summary, artifacts=artifacts)
        out = {**update, "visits": {**visits, nid: visit}}
        if branch is not None:
            out["branches"] = {**branches, nid: branch}
        return out

    run_node.__name__ = f"node_{nid}"
    return run_node
