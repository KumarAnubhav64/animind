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


def init_db():
    from app.db.models import Base

    engine = get_engine()
    Base.metadata.create_all(engine)

    # `create_all` does not add columns to an existing SQLite database. Keep
    # the small prototype migration here so upgrades do not lose spec context.
    columns = {column["name"] for column in inspect(engine).get_columns("scenes")}
    if "spec_json" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE scenes ADD COLUMN spec_json TEXT"))
    project_columns = {column["name"] for column in inspect(engine).get_columns("projects")}
    if "visual_ledger" not in project_columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE projects ADD COLUMN visual_ledger TEXT"))
    if "research_brief" not in project_columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE projects ADD COLUMN research_brief TEXT"))

    columns = {column["name"] for column in inspect(engine).get_columns("scenes")}
    if "treatment_md" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE scenes ADD COLUMN treatment_md TEXT"))
