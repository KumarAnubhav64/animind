"""Per-project pub/sub for SSE progress events."""

import asyncio
from collections import defaultdict, deque
from contextvars import ContextVar
from typing import NamedTuple

_subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
_history: dict[str, deque[dict]] = defaultdict(lambda: deque(maxlen=250))


class ActiveNodeRun(NamedTuple):
    graph_node_id: str
    visit: int


# Set by the workflow compiler around a node's run(), so the agents' own
# "workflow" events can be tied to the graph node visit that emitted them.
current_node_run: ContextVar[ActiveNodeRun | None] = ContextVar("current_node_run", default=None)


def subscribe(project_id: str) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue()
    _subscribers[project_id].add(q)
    return q


def unsubscribe(project_id: str, q: asyncio.Queue):
    _subscribers[project_id].discard(q)


def history(project_id: str) -> list[dict]:
    return list(_history.get(project_id, ()))


async def publish(project_id: str, event: dict):
    run = current_node_run.get()
    if run is not None and event.get("type") == "workflow":
        if "graph_node_id" not in event or "visit" not in event:
            event = {**event}
            event.setdefault("graph_node_id", run.graph_node_id)
            event.setdefault("visit", run.visit)
    _history[project_id].append(event)
    for q in list(_subscribers.get(project_id, ())):
        await q.put(event)


def forget(project_id: str) -> None:
    """Drop a deleted project's event history."""
    _history.pop(project_id, None)
