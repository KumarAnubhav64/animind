from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


def _engine_url() -> str:
    url = get_settings().database_url
    return url if "://" in url else f"sqlite:///{url}"


def _configure_sqlite(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


_engine = None
_session_factory: sessionmaker[Session] | None = None


def get_engine():
    global _engine
    if _engine is None:
        url = _engine_url()
        is_sqlite = url.startswith("sqlite")
        _engine = create_engine(url, connect_args={"check_same_thread": False} if is_sqlite else {})
        if is_sqlite:
            event.listen(_engine, "connect", _configure_sqlite)
    return _engine


def reset_engine() -> None:
    """Forget the cached engine and session factory (tests, settings changes)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _session_factory


def make_session() -> Session:
    return get_session_factory()()


BASELINE_REVISION = "0001_baseline"

# Columns the pre-Alembic prototype added with ad-hoc ALTERs. A legacy database
# is brought up to the baseline with these before being stamped.
_LEGACY_COLUMNS = {
    "projects": {"visual_ledger": "TEXT", "research_brief": "TEXT"},
    "scenes": {"spec_json": "TEXT", "qa_warning": "TEXT", "treatment_md": "TEXT"},
}


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    return config


def _adopt_legacy_schema(connection) -> bool:
    """Patch a pre-Alembic database up to the baseline. True if it was legacy."""
    from app.db.models import Message

    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if "projects" not in tables:
        return False
    if "alembic_version" in tables:
        # A previous adoption may have failed after its DDL was autocommitted
        # but before the stamp survived: an empty version table is still legacy.
        if connection.execute(text("SELECT COUNT(*) FROM alembic_version")).scalar():
            return False
    for table, columns in _LEGACY_COLUMNS.items():
        if table not in tables:
            continue
        existing = {column["name"] for column in inspector.get_columns(table)}
        for name, ddl in columns.items():
            if name not in existing:
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
    if "messages" not in tables:
        Message.__table__.create(connection)
    return True


def init_db() -> None:
    config = alembic_config()
    with get_engine().begin() as connection:
        config.attributes["connection"] = connection
        if _adopt_legacy_schema(connection):
            command.stamp(config, BASELINE_REVISION)
        command.upgrade(config, "head")
