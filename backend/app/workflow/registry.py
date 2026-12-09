"""Node type registry."""
from __future__ import annotations

import importlib
import pkgutil

from app.workflow.types import NodeType


class Registry:
    def __init__(self) -> None:
        self._types: dict[str, type[NodeType]] = {}

    def register(self, cls: type[NodeType]) -> type[NodeType]:
        if cls.type in self._types:
            raise ValueError(f"Node type already registered: {cls.type}")
        self._types[cls.type] = cls
        return cls

    def get(self, type_name: str) -> type[NodeType]:
        try:
            return self._types[type_name]
        except KeyError:
            raise KeyError(f"Unknown node type: {type_name}") from None

    def all(self) -> list[type[NodeType]]:
        return list(self._types.values())


default_registry = Registry()


def register(cls: type[NodeType]) -> type[NodeType]:
    return default_registry.register(cls)


def get_node_type(type_name: str) -> type[NodeType]:
    return default_registry.get(type_name)


def all_node_types() -> list[type[NodeType]]:
    return default_registry.all()


def load_builtin_nodes() -> None:
    """Import every module in app.workflow.nodes so they self-register (idempotent)."""
    import app.workflow.nodes as pkg

    for m in pkgutil.iter_modules(pkg.__path__):
        importlib.import_module(f"{pkg.__name__}.{m.name}")
