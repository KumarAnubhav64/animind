"""Workflows, per-project workflow snapshot/outline, and node run history."""

import sqlalchemy as sa
from alembic import op

revision = "0004_workflows"
down_revision = "0003_relative_media_paths"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workflows",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("graph_json", sa.Text(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("builtin", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("builtin_version", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    # Plain ADD COLUMN (not batch): recreating `projects` would trip FKs from scenes/messages.
    op.execute("ALTER TABLE projects ADD COLUMN workflow_id VARCHAR REFERENCES workflows (id)")
    op.add_column("projects", sa.Column("workflow_snapshot", sa.Text(), nullable=True))
    op.add_column("projects", sa.Column("outline_json", sa.Text(), nullable=True))
    op.create_table(
        "node_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("scene_id", sa.String(), nullable=True),
        sa.Column("graph_node_id", sa.String(), nullable=False),
        sa.Column("node_type", sa.String(), nullable=False),
        sa.Column("visit", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("branch", sa.String(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("summary_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("artifacts_json", sa.Text(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_node_runs_project_id", "node_runs", ["project_id"])
    op.create_index("ix_node_runs_scene_id", "node_runs", ["scene_id"])


def downgrade() -> None:
    op.drop_index("ix_node_runs_scene_id", table_name="node_runs")
    op.drop_index("ix_node_runs_project_id", table_name="node_runs")
    op.drop_table("node_runs")
    # SQLite cannot drop an FK column in place; batch recreates `projects` (needs FK checks off).
    with op.batch_alter_table("projects") as batch:
        batch.drop_column("outline_json")
        batch.drop_column("workflow_snapshot")
        batch.drop_column("workflow_id")
    op.drop_table("workflows")
