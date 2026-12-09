"""Frontend-revamp B1: param validation, single default, run ids."""
import json

from test_workflow_runner import SceneStubs, _project, _run, _run_scene, _scene, db  # noqa: F401


def _wf_with(node_id, params):
    from app.workflow.store import load_default_workflow

    wf = load_default_workflow()
    wf.node(node_id).params = params
    return wf


def _bad(wf):
    from app.workflow.validator import validate_workflow

    return [i for i in validate_workflow(wf) if i.code == "bad_param"]


def test_bad_param_types_and_ranges():
    assert _bad(_wf_with("render", {"max_attempts": 3})) == []
    out = _bad(_wf_with("render", {"max_attempts": 99}))
    assert len(out) == 1 and out[0].node_id == "render"
    assert out[0].message == "Render: max_attempts must be between 1 and 10"
    assert len(_bad(_wf_with("render", {"max_attempts": 0}))) == 1
    assert len(_bad(_wf_with("render", {"max_attempts": True}))) == 1  # bool is not an int
    assert len(_bad(_wf_with("render", {"max_attempts": "3"}))) == 1
    assert len(_bad(_wf_with("render", {"max_attempts": 2.5}))) == 1

    from app.workflow.registry import default_registry, load_builtin_nodes

    load_builtin_nodes()
    specs = [(t, s) for t in default_registry.all() for s in t.params if s.type in ("bool", "select")]
    for t, s in specs:
        wf = _wf_with("render", {})
        node = next((n for n in wf.nodes if n.type == t.type), None)
        if node is None:
            continue
        node.params = {s.name: "nope" if s.type == "select" else 1}
        out = [i for i in _bad(wf) if i.node_id == node.id]
        assert out and s.name in out[0].message and t.label in out[0].message


def test_unknown_param_rejected():
    out = _bad(_wf_with("render", {"bogus": 1}))
    assert len(out) == 1
    assert out[0].node_id == "render"
    assert "Render" in out[0].message and "bogus" in out[0].message


def test_resolve_params_errors_name_the_param():
    import pytest

    from app.workflow.registry import default_registry, load_builtin_nodes

    load_builtin_nodes()
    render = default_registry.get("render")
    with pytest.raises(ValueError, match="max_attempts"):
        render.resolve_params({"max_attempts": "abc"})
    assert render.resolve_params({"max_attempts": 99})["max_attempts"] == 10  # still clamps


def test_set_default_keeps_exactly_one(db):
    import pytest

    from app.db.repositories import workflow_repo

    a = workflow_repo.create(name="a", description="", graph_json="{}", is_default=False, builtin=False)
    b = workflow_repo.create(name="b", description="", graph_json="{}", is_default=False, builtin=False)
    assert workflow_repo.set_default(a.id).id == a.id
    assert [r.id for r in workflow_repo.list() if r.is_default] == [a.id]
    workflow_repo.set_default(b.id)
    assert [r.id for r in workflow_repo.list() if r.is_default] == [b.id]
    with pytest.raises(KeyError):
        workflow_repo.set_default("missing")
    assert [r.id for r in workflow_repo.list() if r.is_default] == [b.id]


def test_partial_unique_index_blocks_two_defaults(isolated_storage):
    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.db.repositories import workflow_repo
    from app.db.session import init_db

    init_db()

    workflow_repo.create(name="a", description="", graph_json="{}", is_default=True, builtin=False)
    with pytest.raises(IntegrityError):
        workflow_repo.create(name="b", description="", graph_json="{}", is_default=True, builtin=False)


def test_regenerate_starts_new_run_id(db, monkeypatch):
    from app.db.repositories import node_run_repo

    SceneStubs(monkeypatch)
    p = _project()
    s = _scene(p.id)
    _run(_run_scene(s))
    _run(_run_scene(s))
    rows = node_run_repo.list_for_project(p.id)
    run_ids = {r.run_id for r in rows}
    assert None not in run_ids and len(run_ids) == 2
    for rid in run_ids:
        mine = [r for r in rows if r.run_id == rid]
        assert {r.visit for r in mine if r.graph_node_id == "render"} == {1}
        assert len({r.graph_node_id for r in mine}) == len(mine)  # one visit-1 row per node


def test_studio_run_shares_one_run_id(db, monkeypatch):
    from app.db.repositories import node_run_repo
    from app.workflow.runner import run_studio_workflow
    from app.workflow.store import load_default_workflow
    from test_workflow_runner import StudioStubs

    StudioStubs(monkeypatch, approve_on=1)
    p = _project()
    _run(run_studio_workflow(load_default_workflow(), p.id, "boats", "beginner", None))
    rows = node_run_repo.list_for_project(p.id)
    assert rows and len({r.run_id for r in rows}) == 1 and rows[0].run_id


def test_migration_0005_cleans_defaults_and_downgrades(isolated_storage):
    from alembic import command
    from sqlalchemy import inspect, text

    from app.db.session import alembic_config, get_engine, init_db

    init_db()
    cfg = alembic_config()
    command.downgrade(cfg, "0004_workflows")
    insp = inspect(get_engine())
    assert "run_id" not in {c["name"] for c in insp.get_columns("node_runs")}
    assert "ux_workflows_single_default" not in {i["name"] for i in insp.get_indexes("workflows")}
    with get_engine().begin() as c:
        for i, (b, ts) in enumerate([(0, "2026-01-02"), (1, "2026-01-03"), (1, "2026-01-01")]):
            c.execute(text(
                "INSERT INTO workflows (id, name, description, graph_json, is_default, builtin, created_at, updated_at) "
                "VALUES (:i, 'n', '', '{}', 1, :b, :t, :t)"), {"i": f"w{i}", "b": b, "t": ts})
    command.upgrade(cfg, "head")
    insp = inspect(get_engine())
    assert "run_id" in {c["name"] for c in insp.get_columns("node_runs")}
    assert {"ux_workflows_single_default", } <= {i["name"] for i in insp.get_indexes("workflows")}
    assert "ix_node_runs_run_id" in {i["name"] for i in insp.get_indexes("node_runs")}
    with get_engine().connect() as c:
        defaults = [r[0] for r in c.execute(text("SELECT id FROM workflows WHERE is_default = 1"))]
    assert defaults == ["w2"]  # oldest built-in kept
