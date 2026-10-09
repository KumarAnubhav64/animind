"""Indexes for status filters and newest-first listing; one scene per (project, idx)."""

import sqlalchemy as sa
from alembic import op

revision = "0002_indexes"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def _check_no_duplicate_scene_order() -> None:
    rows = op.get_bind().execute(
        sa.text(
            "SELECT project_id, idx, COUNT(*) FROM scenes "
            "GROUP BY project_id, idx HAVING COUNT(*) > 1 LIMIT 5"
        )
    ).fetchall()
    if rows:
        pairs = ", ".join(f"(project_id={r[0]}, idx={r[1]})" for r in rows)
        raise RuntimeError(
            f"Cannot add unique scene order: duplicate scenes exist for {pairs} (showing up to 5). "
            "Delete or renumber the duplicate scenes, then restart."
        )


def upgrade() -> None:
    _check_no_duplicate_scene_order()
    op.create_index("ix_projects_status", "projects", ["status"])
    op.create_index("ix_projects_created_at", "projects", ["created_at"])
    op.create_index("ix_scenes_status", "scenes", ["status"])
    op.create_index("uq_scenes_project_idx", "scenes", ["project_id", "idx"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_scenes_project_idx", table_name="scenes")
    op.drop_index("ix_scenes_status", table_name="scenes")
    op.drop_index("ix_projects_created_at", table_name="projects")
    op.drop_index("ix_projects_status", table_name="projects")
