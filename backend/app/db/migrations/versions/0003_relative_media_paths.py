"""Store media paths relative to the media root (was: absolute / launch-dir relative)."""

import sqlalchemy as sa
from alembic import op

revision = "0003_relative_media_paths"
down_revision = "0002_indexes"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("scenes", "video_path"),
    ("scenes", "audio_path"),
    ("projects", "final_video_path"),
    ("messages", "video_path"),
)


def upgrade() -> None:
    from app.config import BACKEND_DIR
    from app.storage import media_root, normalize_legacy

    bind = op.get_bind()
    root = media_root()
    for table, column in _COLUMNS:
        rows = bind.execute(sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")).all()
        for row_id, value in rows:
            new_value = normalize_legacy(value, root, BACKEND_DIR)
            if new_value != value:
                bind.execute(
                    sa.text(f"UPDATE {table} SET {column} = :value WHERE id = :id"),
                    {"value": new_value, "id": row_id},
                )


def downgrade() -> None:
    from app.storage import media_root

    bind = op.get_bind()
    root = media_root()
    for table, column in _COLUMNS:
        rows = bind.execute(sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")).all()
        for row_id, value in rows:
            if not value.startswith("/"):
                bind.execute(
                    sa.text(f"UPDATE {table} SET {column} = :value WHERE id = :id"),
                    {"value": str(root / value), "id": row_id},
                )
