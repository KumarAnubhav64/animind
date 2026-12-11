import sqlite3
from pathlib import Path

from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

LEGACY_SQL = """
CREATE TABLE projects (id VARCHAR NOT NULL PRIMARY KEY, topic TEXT NOT NULL, audience_level VARCHAR NOT NULL,
  subject VARCHAR, status VARCHAR NOT NULL, error TEXT, final_video_path VARCHAR,
  created_at DATETIME DEFAULT (CURRENT_TIMESTAMP) NOT NULL);
CREATE TABLE scenes (id VARCHAR NOT NULL PRIMARY KEY, project_id VARCHAR NOT NULL REFERENCES projects (id),
  idx INTEGER NOT NULL, title TEXT NOT NULL, narration TEXT NOT NULL, visual_description TEXT, manim_code TEXT,
  status VARCHAR NOT NULL, error TEXT, attempts INTEGER NOT NULL, video_path VARCHAR, audio_path VARCHAR,
  duration_s FLOAT);
CREATE INDEX ix_scenes_project_id ON scenes (project_id);
INSERT INTO projects (id, topic, audience_level, status) VALUES ('p1', 'Gravity', 'beginner', 'drafting');
INSERT INTO scenes (id, project_id, idx, title, narration, status, attempts)
  VALUES ('s1', 'p1', 0, 'Intro', 'Hello', 'pending', 0);
"""


def _head() -> str:
    from app.db.session import alembic_config

    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def _version() -> str:
    from app.db.session import get_engine

    with get_engine().connect() as conn:
        return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


def test_fresh_database_is_created_at_head(isolated_storage):
    from app.db.session import get_engine, init_db

    init_db()
    insp = inspect(get_engine())
    assert {"projects", "scenes", "messages", "alembic_version"} <= set(insp.get_table_names())
    scene_indexes = {i["name"] for i in insp.get_indexes("scenes")}
    assert {"ix_scenes_project_id", "ix_scenes_status", "uq_scenes_project_idx"} <= scene_indexes
    project_indexes = {i["name"] for i in insp.get_indexes("projects")}
    assert {"ix_projects_status", "ix_projects_created_at"} <= project_indexes
    assert _version() == _head()


def test_legacy_database_is_adopted_without_data_loss(isolated_storage):
    from app.config import get_settings
    from app.db.repositories import project_repo, scene_repo
    from app.db.session import get_engine, init_db

    raw = sqlite3.connect(Path(get_settings().database_url))
    raw.executescript(LEGACY_SQL)
    raw.close()

    init_db()

    insp = inspect(get_engine())
    scene_cols = {c["name"] for c in insp.get_columns("scenes")}
    assert {"spec_json", "treatment_md", "qa_warning"} <= scene_cols
    project_cols = {c["name"] for c in insp.get_columns("projects")}
    assert {"visual_ledger", "research_brief"} <= project_cols
    assert "messages" in insp.get_table_names()
    assert project_repo.get("p1").topic == "Gravity"
    assert scene_repo.get("s1").narration == "Hello"
    assert _version() == _head()


def test_init_db_is_idempotent(isolated_storage):
    from app.db.session import init_db

    init_db()
    init_db()
    assert _version() == _head()


def test_duplicate_scene_index_is_rejected(isolated_storage):
    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.db.repositories import project_repo, scene_repo
    from app.db.session import init_db

    init_db()
    project_repo.create(id="p1", topic="t", audience_level="beginner", status="drafting")
    scene_repo.create(id="a", project_id="p1", idx=0, title="t", narration="n", status="pending", attempts=0)
    with pytest.raises(IntegrityError):
        scene_repo.create(id="b", project_id="p1", idx=0, title="t", narration="n", status="pending", attempts=0)


DUP_SQL = """
INSERT INTO scenes (id, project_id, idx, title, narration, status, attempts)
  VALUES ('s2', 'p1', 0, 'Dup', 'Again', 'pending', 0);
"""


def _legacy_with_duplicate():
    from app.config import get_settings

    raw = sqlite3.connect(Path(get_settings().database_url))
    raw.executescript(LEGACY_SQL + DUP_SQL)
    raw.close()


def test_duplicate_scene_order_fails_with_clear_message(isolated_storage):
    import pytest

    from app.db.session import init_db

    _legacy_with_duplicate()
    with pytest.raises(RuntimeError, match="p1"):
        init_db()


def test_failed_legacy_upgrade_is_recoverable(isolated_storage):
    import pytest

    from app.config import get_settings
    from app.db.repositories import project_repo, scene_repo
    from app.db.session import init_db

    _legacy_with_duplicate()
    with pytest.raises(RuntimeError):
        init_db()

    raw = sqlite3.connect(Path(get_settings().database_url))
    raw.execute("DELETE FROM scenes WHERE id = 's2'")
    raw.commit()
    raw.close()

    init_db()
    assert _version() == _head()
    assert project_repo.get("p1").topic == "Gravity"
    assert scene_repo.get("s1").narration == "Hello"
