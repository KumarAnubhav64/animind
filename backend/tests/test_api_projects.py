from datetime import datetime

from fastapi.testclient import TestClient


def _client():
    from app.main import app

    return TestClient(app)


def _seed():
    from app.db.repositories import project_repo, scene_repo

    project_repo.create(id="old", topic="Old", audience_level="beginner", status="ready",
                        created_at=datetime(2026, 9, 1, 10, 0, 0))
    project_repo.create(id="new", topic="New", audience_level="beginner", status="producing",
                        created_at=datetime(2026, 9, 2, 10, 0, 0))
    scene_repo.create(id="a", project_id="old", idx=0, title="t", narration="n", status="ready", attempts=1, manim_code="x")
    scene_repo.create(id="b", project_id="old", idx=1, title="t", narration="n", status="failed", attempts=1)


def test_list_projects_returns_light_summaries_newest_first(isolated_storage):
    from app.db.session import init_db

    init_db()
    with _client() as client:  # startup reconcile runs first; seed afterwards so it can't rewrite statuses
        _seed()
        rows = client.get("/api/projects").json()
    assert [r["id"] for r in rows] == ["new", "old"]
    old = rows[1]
    assert old == {
        "id": "old", "topic": "Old", "status": "ready",
        "created_at": "2026-09-01T10:00:00", "scene_count": 2, "ready_count": 1,
    }
    assert rows[0]["scene_count"] == 0 and rows[0]["ready_count"] == 0


def test_list_projects_paginates_and_validates(isolated_storage):
    from app.db.session import init_db

    init_db()
    with _client() as client:
        _seed()
        assert [r["id"] for r in client.get("/api/projects?limit=1").json()] == ["new"]
        assert [r["id"] for r in client.get("/api/projects?limit=1&offset=1").json()] == ["old"]
        assert client.get("/api/projects?limit=0").status_code == 422
        assert client.get("/api/projects?limit=201").status_code == 422
        assert client.get("/api/projects?offset=-1").status_code == 422
