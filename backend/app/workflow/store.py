"""Built-in default workflow: load from file, sync into the DB, resolve a project's snapshot."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.db.models import Project, WorkflowRow
from app.db.repositories import workflow_repo
from app.workflow.registry import get_node_type, load_builtin_nodes
from app.workflow.types import Workflow
from app.workflow.validator import validate_workflow

BUILTIN_DEFAULT_PATH = Path(__file__).with_name("default_workflow.json")


def load_default_workflow() -> Workflow:
    wf = Workflow.model_validate_json(BUILTIN_DEFAULT_PATH.read_text(encoding="utf-8"))
    issues = validate_workflow(wf)
    if issues:
        raise ValueError("Built-in default workflow is invalid: " + "; ".join(i.message for i in issues))
    return wf


def sync_builtin_default() -> WorkflowRow:
    wf = load_default_workflow()
    graph_json = json.dumps(wf.model_dump(mode="json"), ensure_ascii=False)
    row = workflow_repo.get_builtin()
    if row is None:
        has_default = any(w.is_default for w in workflow_repo.list())
        return workflow_repo.create(
            name=wf.name,
            description=wf.description,
            graph_json=graph_json,
            is_default=not has_default,
            builtin=True,
            builtin_version=wf.version,
        )
    if row.builtin_version is None or wf.version > row.builtin_version:
        row = workflow_repo.update(
            row.id,
            name=wf.name,
            description=wf.description,
            graph_json=graph_json,
            builtin_version=wf.version,
        )
    return row


def snapshot_for(project: Project) -> Workflow:
    if project.workflow_snapshot:
        return Workflow.model_validate_json(project.workflow_snapshot)
    row = workflow_repo.get_builtin() or sync_builtin_default()
    return Workflow.model_validate_json(row.graph_json)


def effective_node_param(wf: Workflow, node_type: str, name: str, *, absent: Any = None) -> Any:
    """Effective value of ``name`` on the workflow's first ``node_type`` node:
    the explicit param, else the env setting an unset param inherits, else the
    param default. ``absent`` when the workflow has no such node."""
    nodes = [n for n in wf.nodes if n.type == node_type]
    if not nodes:
        return absent
    load_builtin_nodes()
    cls = get_node_type(node_type)
    return cls.effective_param(cls.resolve_params(nodes[0].params), name)
