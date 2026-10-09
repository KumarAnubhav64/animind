"""Alembic environment. Uses the app's engine (anchored path + SQLite pragmas);
`init_db` passes an open connection via `config.attributes["connection"]`."""

from alembic import context

from app.db.models import Base
from app.db.session import get_engine

target_metadata = Base.metadata


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise RuntimeError("Offline migrations are not supported; run against a database.")

_connection = context.config.attributes.get("connection")
if _connection is not None:
    _run(_connection)
else:
    with get_engine().connect() as connection:
        _run(connection)
        connection.commit()
