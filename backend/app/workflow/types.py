"""Workflow models and the NodeType base class."""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, ClassVar, Literal

from pydantic import BaseModel, Field

from app.config import get_settings

Scope = Literal["studio", "scene", "project"]
Kind = Literal["graph", "orchestrated"]


class ParamSpec(BaseModel):
    name: str
    type: Literal["bool", "int", "str", "text", "select"]
    default: Any = None
    label: str
    options: list[str] | None = None
    min: int | None = None
    max: int | None = None
    settings_key: str | None = None
    prompt_key: str | None = None


class WorkflowNode(BaseModel):
    id: str
    type: str
    params: dict[str, Any] = Field(default_factory=dict)
    position: tuple[float, float] = (0.0, 0.0)
    parent: str | None = None


class WorkflowEdge(BaseModel):
    id: str
    source: str
    source_branch: str = "next"
    target: str


class Workflow(BaseModel):
    version: int = 1
    name: str
    description: str = ""
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]

    def node(self, id: str) -> WorkflowNode:
        for n in self.nodes:
            if n.id == id:
                return n
        raise KeyError(id)

    def out_edges(self, id: str) -> list[WorkflowEdge]:
        return [e for e in self.edges if e.source == id]

    def children(self, group_id: str) -> list[WorkflowNode]:
        return [n for n in self.nodes if n.parent == group_id]


class NodeContext(BaseModel):
    graph_node_id: str
    visit: int
    project_id: str | None = None
    scene_id: str | None = None
    workdir: Path | None = None


class NodeRunRecord(BaseModel):
    project_id: str
    scene_id: str | None = None
    run_id: str | None = None
    graph_node_id: str
    node_type: str
    visit: int
    status: Literal["running", "done", "failed", "skipped"]
    branch: str | None = None
    started_at: datetime
    finished_at: datetime | None = None
    summary: dict = Field(default_factory=dict)
    artifacts: dict[str, str] = Field(default_factory=dict)


RunRecorder = Callable[[NodeRunRecord], Awaitable[None]]


class NodeType(ABC):
    type: ClassVar[str]
    label: ClassVar[str]
    category: ClassVar[str]
    scope: ClassVar[Scope]
    kind: ClassVar[Kind] = "graph"
    legacy_name: ClassVar[str | None] = None
    agent_label: ClassVar[str | None] = None
    requires: ClassVar[tuple[str, ...]] = ()
    produces: ClassVar[tuple[str, ...]] = ()
    branches: ClassVar[tuple[str, ...]] = ("next",)
    loop_limits: ClassVar[dict[str, str]] = {}  # branch -> param name; override per subclass, never mutate
    params: ClassVar[tuple[ParamSpec, ...]] = ()

    @abstractmethod
    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict: ...

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        return "next"

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        return {}

    @classmethod
    def resolve_params(cls, raw: dict) -> dict:
        specs = {s.name: s for s in cls.params}
        unknown = set(raw) - set(specs)
        if unknown:
            raise ValueError(f"{cls.label}: unknown param(s) {', '.join(sorted(unknown))}")
        out: dict[str, Any] = {}
        for name, spec in specs.items():
            value = raw.get(name)
            if value is None:
                value = spec.default
            if value is not None:
                if spec.type == "int":
                    if isinstance(value, bool):
                        raise ValueError(f"{cls.label}: {name} must be an integer")
                    try:
                        value = int(value)
                    except (TypeError, ValueError):
                        raise ValueError(f"{cls.label}: {name} must be an integer, got {value!r}") from None
                    if spec.min is not None:
                        value = max(spec.min, value)
                    if spec.max is not None:
                        value = min(spec.max, value)
                elif spec.type == "select" and spec.options is not None and value not in spec.options:
                    raise ValueError(f"{cls.label}: {name} must be one of {spec.options}, got {value!r}")
            out[name] = value
        return out

    @classmethod
    def settings_overrides(cls, params: dict) -> dict:
        return {
            s.settings_key: params[s.name]
            for s in cls.params
            if s.settings_key and params.get(s.name) is not None
        }

    @classmethod
    def effective_param(cls, params: dict, name: str) -> Any:
        """The param's value, or the env setting it inherits when unset (None)."""
        value = params.get(name)
        if value is None:
            spec = next((s for s in cls.params if s.name == name), None)
            if spec is not None and spec.settings_key:
                value = getattr(get_settings(), spec.settings_key, None)
        return value

    @classmethod
    def prompt_map(cls, params: dict) -> dict[str, str | None]:
        return {s.prompt_key: params.get(s.name) for s in cls.params if s.prompt_key}

    @classmethod
    def describe(cls) -> dict:
        return {
            "type": cls.type,
            "label": cls.label,
            "category": cls.category,
            "scope": cls.scope,
            "kind": cls.kind,
            "branches": list(cls.branches),
            "loop_limits": dict(cls.loop_limits),
            "requires": list(cls.requires),
            "produces": list(cls.produces),
            "params": [s.model_dump() for s in cls.params],
        }
