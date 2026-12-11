"""Static validation of workflows (spec 5.4, 5.9.4). Returns every issue found."""
from __future__ import annotations

from collections import defaultdict, deque

from pydantic import BaseModel

from app.workflow.registry import Registry, default_registry, load_builtin_nodes
from app.workflow.types import NodeType, Workflow, WorkflowEdge, WorkflowNode

STUDIO_INITIAL_KEYS = frozenset({"topic", "audience_level", "subject", "project_id"})
SCENE_INITIAL_KEYS = frozenset({
    "project_id", "scene_id", "scene_idx", "title", "narration",
    "visual_description", "project_topic", "context", "recent_specs",
})

_SINGLETONS = ("topic_input", "storyboard_gate", "for_each_scene", "stitch", "fail_project")


class ValidationIssue(BaseModel):
    code: str
    message: str
    node_id: str | None = None
    edge_id: str | None = None


def validate_workflow(wf: Workflow, registry: Registry | None = None) -> list[ValidationIssue]:
    if registry is None:
        load_builtin_nodes()
        registry = default_registry
    issues: list[ValidationIssue] = []

    def add(code: str, message: str, node_id: str | None = None, edge_id: str | None = None) -> None:
        issues.append(ValidationIssue(code=code, message=message, node_id=node_id, edge_id=edge_id))

    nodes = {n.id: n for n in wf.nodes}
    types: dict[str, type[NodeType]] = {}
    for n in wf.nodes:
        try:
            types[n.id] = registry.get(n.type)
        except KeyError:
            add("unknown_type", f"Unknown node type '{n.type}'", node_id=n.id)

    # --- params (raw values, as saved; run time clamps, validation reports) ---
    for n in wf.nodes:
        if n.id in types:
            _check_params(types[n.id], n, add)

    # Edges whose endpoints exist; dangling ones are reported once.
    edges: list[WorkflowEdge] = []
    for e in wf.edges:
        missing = [x for x in (e.source, e.target) if x not in nodes]
        if missing:
            add("unknown_node", f"Edge references missing node '{missing[0]}'", edge_id=e.id)
        else:
            edges.append(e)

    def scope_of(nid: str) -> str | None:
        t = types.get(nid)
        return t.scope if t else None

    # --- cardinality -------------------------------------------------
    by_type: dict[str, list[WorkflowNode]] = defaultdict(list)
    for n in wf.nodes:
        by_type[n.type].append(n)
    for t in _SINGLETONS:
        if len(by_type.get(t, [])) != 1:
            add("cardinality", f"Workflow needs exactly one {t} node (found {len(by_type.get(t, []))})")
    groups = by_type.get("for_each_scene", [])
    group_ids = {g.id for g in groups}
    if len(groups) == 1:
        kids = {c.type for c in wf.children(groups[0].id)}
        for t in ("accept_scene", "fail_scene"):
            if t not in kids:
                add("cardinality", f"Scene group needs at least one {t} node", node_id=groups[0].id)

    # --- scope: parents ----------------------------------------------
    for n in wf.nodes:
        sc = scope_of(n.id)
        if sc is None:
            continue
        label = types[n.id].label
        if sc == "scene":
            if n.parent not in group_ids:
                add("scope", f"{label} is a scene node and must sit inside the scene group", node_id=n.id)
        elif n.parent is not None:
            add("scope", f"{label} must not be inside the scene group", node_id=n.id)

    # --- scope: edges, unknown_branch ---------------------------------
    for e in edges:
        st, tt = types.get(e.source), types.get(e.target)
        if st is None or tt is None:
            continue
        if not st.branches:
            add("unknown_branch", f"{st.label} is terminal and has no outgoing branches", node_id=e.source, edge_id=e.id)
        elif e.source_branch not in st.branches:
            add("unknown_branch", f"{st.label} has no branch '{e.source_branch}'", node_id=e.source, edge_id=e.id)
        ss, ts = st.scope, tt.scope
        ok: bool
        if ss == "scene":
            ok = ts == "scene" and nodes[e.source].parent == nodes[e.target].parent
        elif ts == "scene":
            ok = st.type == "for_each_scene" \
                and e.source_branch == "each" and nodes[e.target].parent == e.source
        elif ss == "studio":
            ok = ts == "studio" or tt.type == "storyboard_gate"
        else:  # project
            ok = ts == "project"
        if not ok:
            add("scope", f"{st.label} -> {tt.label} crosses a scope boundary", edge_id=e.id)

    # --- branch connectivity -----------------------------------------
    for n in wf.nodes:
        t = types.get(n.id)
        if t is None:
            continue
        for b in t.branches:
            cnt = [e for e in edges if e.source == n.id and e.source_branch == b]
            if not cnt:
                add("branch_unconnected", f"{t.label} branch '{b}' is not connected", node_id=n.id)
            elif len(cnt) > 1:
                for e in cnt:
                    add("branch_multi", f"{t.label} branch '{b}' has {len(cnt)} connections", node_id=n.id, edge_id=e.id)

    # --- reachability ------------------------------------------------
    adj: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        adj[e.source].append(e.target)
    entries = [n.id for n in by_type.get("topic_input", [])]
    if entries:
        seen = set(entries)
        q = deque(entries)
        while q:
            for nxt in adj[q.popleft()]:
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        for n in wf.nodes:
            if n.id not in seen:
                label = types[n.id].label if n.id in types else n.type
                add("unreachable", f"{label} is not reachable from the start", node_id=n.id)

    # --- bounded cycles ----------------------------------------------
    def is_loop_edge(e: WorkflowEdge) -> bool:
        return e.source_branch in types[e.source].loop_limits

    scoped_edges: dict[str, list[WorkflowEdge]] = defaultdict(list)
    for e in edges:
        if e.source in types and e.target in types and scope_of(e.source) == scope_of(e.target):
            scoped_edges[scope_of(e.source)].append(e)  # type: ignore[index]
    for sc, es in scoped_edges.items():
        kept = [e for e in es if not is_loop_edge(e)]
        for nid in sorted(_cyclic_nodes(kept)):
            add("unbounded_cycle", f"{types[nid].label} is part of a cycle with no bounded loop branch", node_id=nid)

    # --- data requirements -------------------------------------------
    scene_entries = sorted({
        e.target for e in edges
        if e.source_branch == "each" and e.source in group_ids and scope_of(e.target) == "scene"
    })
    _missing_inputs(types, edges, "studio", entries, STUDIO_INITIAL_KEYS, add)
    _missing_inputs(types, edges, "scene", scene_entries, SCENE_INITIAL_KEYS, add)

    issues.sort(key=lambda i: (i.code, i.node_id or "", i.edge_id or "", i.message))
    return issues


def _cyclic_nodes(edges: list[WorkflowEdge]) -> set[str]:
    """Nodes lying on any cycle (Tarjan SCC; self-loops count)."""
    g: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        g[e.source].append(e.target)
    nodes = set(g) | {t for ts in g.values() for t in ts}
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on: set[str] = set()
    stack: list[str] = []
    out: set[str] = set()
    counter = [0]

    def strong(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w in g[v]:
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1 or v in g[v]:
                out.update(comp)

    for v in sorted(nodes):
        if v not in index:
            strong(v)
    return out


def _missing_inputs(types, edges, scope, entries, initial, add) -> None:
    ids = [nid for nid, t in types.items() if t.scope == scope]
    if not entries or not ids:
        return
    idset = set(ids)
    universe = set(initial)
    for nid in ids:
        universe |= set(types[nid].produces) | set(types[nid].requires)
    preds: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e.source in idset and e.target in idset:
            preds[e.target].append(e.source)
    entry_set = set(entries) & idset
    out = {nid: set(universe) for nid in ids}

    def produced(nid: str, inn: set[str]) -> set[str]:
        return inn | set(types[nid].produces)

    def in_of(nid: str) -> set[str]:
        s = set(initial) if nid in entry_set else set(universe)
        for p in preds[nid]:
            s &= out[p]
        return s

    changed = True
    while changed:
        changed = False
        for nid in ids:
            new = produced(nid, in_of(nid))
            if new != out[nid]:
                out[nid] = new
                changed = True
    for nid in sorted(ids):
        have = in_of(nid)
        for key in sorted(set(types[nid].requires) - have):
            add("missing_input", f"{types[nid].label} needs {key} — connect a node that produces it first", node_id=nid)


def _check_params(t: type[NodeType], node: WorkflowNode, add) -> None:
    specs = {s.name: s for s in t.params}
    for name in sorted(node.params):
        value = node.params[name]
        spec = specs.get(name)
        if spec is None:
            add("bad_param", f"{t.label}: unknown param {name}", node_id=node.id)
            continue
        if value is None:  # unset: falls back to the default
            continue
        if spec.type == "bool":
            if not isinstance(value, bool):
                add("bad_param", f"{t.label}: {name} must be true or false", node_id=node.id)
        elif spec.type == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                add("bad_param", f"{t.label}: {name} must be a whole number", node_id=node.id)
            elif (spec.min is not None and value < spec.min) or (spec.max is not None and value > spec.max):
                if spec.min is not None and spec.max is not None:
                    rng = f"between {spec.min} and {spec.max}"
                elif spec.min is not None:
                    rng = f"at least {spec.min}"
                else:
                    rng = f"at most {spec.max}"
                add("bad_param", f"{t.label}: {name} must be {rng}", node_id=node.id)
        elif spec.type == "select":
            if spec.options is not None and value not in spec.options:
                add("bad_param", f"{t.label}: {name} must be one of {', '.join(spec.options)}", node_id=node.id)
