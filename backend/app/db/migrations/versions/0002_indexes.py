"""Indexes for status filters and newest-first listing; one scene per (project, idx)."""

from alembic import op

revision = "0002_indexes"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_projects_status", "projects", ["status"])
    op.create_index("ix_projects_created_at", "projects", ["created_at"])
    op.create_index("ix_scenes_status", "scenes", ["status"])
    op.create_index("uq_scenes_project_idx", "scenes", ["project_id", "idx"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_scenes_project_idx", table_name="scenes")
    op.drop_index("ix_scenes_status", table_name="scenes")
    op.drop_index("ix_projects_created_at", table_name="projects")
    op.drop_index("ix_projects_status", table_name="projects")
