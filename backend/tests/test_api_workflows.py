import json

from fastapi.testclient import TestClient


def _client():
    from app.main import app

    return TestClient(app)


def _default(client):
    rows = client.get("/api/workflows").json()
    return next(r for r in rows if r["is_default"])


def test_node_types_listed_with_params(isolated_storage):
    with _client() as c:
        rows = c.get("/api/node-types").json()
    by = {r["type"]: r for r in rows}
    assert "topic_input" in by and "writer" in by
    w = by["writer"]
    assert w["legacy_name"] == "write" and w["agent_label"] == "Writer"
    assert isinstance(w["params"], list) and "branches" in w and "requires" in w
    assert by["for_each_scene"]["legacy_name"] is None


def test_create_blank_and_duplicate(isolated_storage):
    with _client() as c:
        d = _default(c)
        r = c.post("/api/workflows", json={"name": "Mine"})
        assert r.status_code == 201
        blank = r.json()
        assert blank["name"] == "Mine" and not blank["builtin"] and not blank["is_default"]
        assert blank["graph"]["name"] == "Mine"
        assert blank["node_count"] == d["node_count"] == len(d["graph"]["nodes"])
        assert blank["version"] == d["graph"]["version"]
        assert blank["graph"]["nodes"] == d["graph"]["nodes"]
        dup = c.post("/api/workflows", json={"name": "ignored", "duplicate_of": blank["id"]})
        assert dup.status_code == 201
        # explicit name wins; omitted name -> "<name> copy"
        assert dup.json()["name"] == "ignored"
        dup2 = c.post("/api/workflows", json={"duplicate_of": blank["id"]})
        assert dup2.status_code == 201 and dup2.json()["name"] == "Mine copy"
        assert c.post("/api/workflows", json={"name": "Mine"}).status_code == 409
        assert c.post("/api/workflows", json={"duplicate_of": "nope"}).status_code == 404
        assert c.get(f"/api/workflows/{blank['id']}").json()["id"] == blank["id"]
        assert c.get("/api/workflows/nope").status_code == 404
        rows = c.get("/api/workflows").json()
    assert rows[0]["builtin"] is True
    rest = [r["name"] for r in rows if not r["builtin"]]
    assert rest == sorted(rest)


def test_put_valid_workflow_saved(isolated_storage):
    with _client() as c:
        w = c.post("/api/workflows", json={"name": "Mine"}).json()
        g = w["graph"]
        g["description"] = "changed"
        r = c.put(f"/api/workflows/{w['id']}", json={"name": "Renamed", "description": "d", "graph": g})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["name"] == "Renamed" and out["description"] == "d"
        assert c.get(f"/api/workflows/{w['id']}").json()["name"] == "Renamed"
        other = c.post("/api/workflows", json={"name": "Other"}).json()
        r = c.put(f"/api/workflows/{other['id']}", json={"name": "Renamed", "graph": other["graph"]})
        assert r.status_code == 409
        assert c.put("/api/workflows/nope", json={"graph": g}).status_code == 404


def test_put_invalid_workflow_rejected(isolated_storage):
    with _client() as c:
        w = c.post("/api/workflows", json={"name": "Mine"}).json()
        g = w["graph"]
        g["nodes"][0]["type"] = "no_such_type"
        r = c.put(f"/api/workflows/{w['id']}", json={"graph": g})
        assert r.status_code == 422
        assert "unknown_type" in {i["code"] for i in r.json()["issues"]}
        stored = c.get(f"/api/workflows/{w['id']}").json()
        assert stored["graph"]["nodes"][0]["type"] != "no_such_type"


def test_put_builtin_rejected(isolated_storage):
    with _client() as c:
        b = next(r for r in c.get("/api/workflows").json() if r["builtin"])
        r = c.put(f"/api/workflows/{b['id']}", json={"graph": b["graph"]})
        assert r.status_code == 409


def test_delete_rules(isolated_storage):
    with _client() as c:
        d = _default(c)
        assert c.delete(f"/api/workflows/{d['id']}").status_code == 409
        w = c.post("/api/workflows", json={"name": "Mine"}).json()
        c.put(f"/api/workflows/{w['id']}/default")
        # builtin that is no longer default is still protected
        assert c.delete(f"/api/workflows/{d['id']}").status_code == 409
        assert c.delete(f"/api/workflows/{w['id']}").status_code == 409  # now default
        c.put(f"/api/workflows/{d['id']}/default")
        assert c.delete(f"/api/workflows/{w['id']}").status_code == 204
        assert c.get(f"/api/workflows/{w['id']}").status_code == 404
        assert c.delete(f"/api/workflows/{w['id']}").status_code == 404


def test_set_default_endpoint(isolated_storage):
    with _client() as c:
        w = c.post("/api/workflows", json={"name": "Mine"}).json()
        r = c.put(f"/api/workflows/{w['id']}/default")
        assert r.status_code == 200 and r.json()["is_default"] is True
        assert [x["id"] for x in c.get("/api/workflows").json() if x["is_default"]] == [w["id"]]
        assert c.put("/api/workflows/nope/default").status_code == 404


def test_validate_endpoint_returns_issues(isolated_storage):
    with _client() as c:
        g = _default(c)["graph"]
        ok = c.post("/api/workflows/validate", json={"graph": g})
        assert ok.status_code == 200 and ok.json() == {"issues": []}
        g2 = json.loads(json.dumps(g))
        g2["nodes"][0]["type"] = "no_such_type"
        bad = c.post("/api/workflows/validate", json={"graph": g2})
        assert bad.status_code == 200
        assert "unknown_type" in {i["code"] for i in bad.json()["issues"]}


def test_delete_workflow_used_by_project_conflict(isolated_storage):
    from app.db.repositories import project_repo

    with _client() as c:
        d = _default(c)
        copy = c.post("/api/workflows", json={"name": "Mine", "duplicate_of": d["id"]}).json()
        project_repo.create(topic="t", workflow_id=copy["id"])
        r = c.delete(f"/api/workflows/{copy['id']}")
    assert r.status_code == 409
