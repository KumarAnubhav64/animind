"""Workflow CRUD, node-type listing and validation endpoints."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.db.models import WorkflowRow
from app.db.repositories import workflow_repo
from app.schemas import (
    NodeTypeOut, WorkflowCreate, WorkflowOut, WorkflowUpdate, WorkflowValidate,
)
from app.workflow.registry import all_node_types, load_builtin_nodes
from app.workflow.types import Workflow
from app.workflow.validator import validate_workflow

router = APIRouter(prefix="/api")


def _out(row: WorkflowRow) -> WorkflowOut:
    graph = Workflow.model_validate_json(row.graph_json)
    return WorkflowOut(
        id=row.id, name=row.name, description=row.description or "",
        builtin=row.builtin, is_default=row.is_default, version=graph.version,
        graph=graph, node_count=len(graph.nodes), updated_at=row.updated_at,
    )


def _get(workflow_id: str) -> WorkflowRow:
    row = workflow_repo.get(workflow_id)
    if row is None:
        raise HTTPException(404, "Workflow not found")
    return row


def _name_taken(name: str, except_id: str | None = None) -> bool:
    return any(w.name == name and w.id != except_id for w in workflow_repo.list())


def _issues_response(issues) -> JSONResponse:
    return JSONResponse({"issues": [i.model_dump() for i in issues]}, status_code=422)


@router.get("/node-types", response_model=list[NodeTypeOut])
def list_node_types():
    load_builtin_nodes()
    return [
        {**t.describe(), "legacy_name": getattr(t, "legacy_name", None),
         "agent_label": getattr(t, "agent_label", None)}
        for t in all_node_types()
    ]


@router.get("/workflows", response_model=list[WorkflowOut])
def list_workflows():
    rows = sorted(workflow_repo.list(), key=lambda r: (not r.builtin, r.name))
    return [_out(r) for r in rows]


@router.post("/workflows/validate")
def validate_graph(body: WorkflowValidate):
    return {"issues": [i.model_dump() for i in validate_workflow(body.graph)]}


@router.post("/workflows", status_code=201, response_model=WorkflowOut)
def create_workflow(body: WorkflowCreate):
    if body.duplicate_of:
        src = _get(body.duplicate_of)
        graph = Workflow.model_validate_json(src.graph_json)
        name = body.name or f"{src.name} copy"
        description = body.description if body.description is not None else (src.description or "")
    else:
        if not body.name:
            raise HTTPException(422, "name is required")
        graph = body.graph or Workflow.model_validate_json(workflow_repo.get_default().graph_json)
        name = body.name
        description = body.description if body.description is not None else graph.description
    if _name_taken(name):
        raise HTTPException(409, f"A workflow named '{name}' already exists")
    graph = graph.model_copy(update={"name": name, "description": description})
    issues = validate_workflow(graph)
    if issues:
        return _issues_response(issues)
    try:
        row = workflow_repo.create(
            name=name, description=description, builtin=False, is_default=False,
            graph_json=json.dumps(graph.model_dump(mode="json"), ensure_ascii=False),
        )
    except IntegrityError:
        raise HTTPException(409, "Could not create workflow")
    return _out(_get(row.id))


@router.get("/workflows/{workflow_id}", response_model=WorkflowOut)
def get_workflow(workflow_id: str):
    return _out(_get(workflow_id))


@router.put("/workflows/{workflow_id}/default", response_model=WorkflowOut)
def set_default(workflow_id: str):
    _get(workflow_id)
    workflow_repo.set_default(workflow_id)
    return _out(_get(workflow_id))


@router.put("/workflows/{workflow_id}", response_model=WorkflowOut)
def update_workflow(workflow_id: str, body: WorkflowUpdate):
    row = _get(workflow_id)
    if row.builtin:
        raise HTTPException(409, "Built-in workflows are read-only; duplicate it to edit")
    name = body.name if body.name is not None else row.name
    description = body.description if body.description is not None else (row.description or "")
    if _name_taken(name, except_id=workflow_id):
        raise HTTPException(409, f"A workflow named '{name}' already exists")
    graph = body.graph.model_copy(update={"name": name, "description": description})
    issues = validate_workflow(graph)
    if issues:
        return _issues_response(issues)
    workflow_repo.update(
        workflow_id, name=name, description=description,
        graph_json=json.dumps(graph.model_dump(mode="json"), ensure_ascii=False),
    )
    return _out(_get(workflow_id))


@router.delete("/workflows/{workflow_id}", status_code=204)
def delete_workflow(workflow_id: str):
    row = _get(workflow_id)
    if row.builtin or row.is_default:
        raise HTTPException(409, "Built-in or default workflows cannot be deleted")
    try:
        workflow_repo.delete(workflow_id)
    except IntegrityError:
        raise HTTPException(409, "Projects were made with this workflow, so it cannot be deleted") from None
    return Response(status_code=204)
