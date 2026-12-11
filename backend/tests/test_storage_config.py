from sqlalchemy import text

from app.config import BACKEND_DIR, Settings


def test_relative_paths_anchor_to_backend_dir():
    s = Settings(media_dir="media", database_url="animind.db", _env_file=None)
    assert s.media_dir == str((BACKEND_DIR / "media").resolve())
    assert s.database_url == str((BACKEND_DIR / "animind.db").resolve())


def test_absolute_paths_and_urls_are_kept(tmp_path):
    s = Settings(media_dir=str(tmp_path / "m"), database_url="postgresql://db/x", _env_file=None)
    assert s.media_dir == str(tmp_path / "m")
    assert s.database_url == "postgresql://db/x"


def test_sqlite_pragmas_are_applied(isolated_storage):
    from app.db.session import get_engine

    with get_engine().connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA busy_timeout")).scalar() == 5000
        assert conn.execute(text("PRAGMA synchronous")).scalar() == 1


def test_isolated_storage_points_at_tmp(isolated_storage):
    from app.config import get_settings

    assert get_settings().database_url == str(isolated_storage / "test.db")
    assert get_settings().media_dir == str(isolated_storage / "media")
