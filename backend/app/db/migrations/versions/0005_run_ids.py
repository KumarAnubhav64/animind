"""Run ids on node runs; at most one default workflow."""

import sqlalchemy as sa
from alembic import op

revision = "0005_run_ids"
down_revision = "0004_workflows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("node_runs", sa.Column("run_id", sa.String(), nullable=True))
    op.create_index("ix_node_runs_run_id", "node_runs", ["run_id"])
    # Keep the oldest built-in (else the oldest) default; clear the rest so the index can be built.
    op.execute(
        "UPDATE workflows SET is_default = 0 WHERE is_default = 1 AND id != ("
        "SELECT id FROM workflows WHERE is_default = 1 "
        "ORDER BY builtin DESC, created_at ASC, id ASC LIMIT 1)"
    )
    op.create_index(
        "ux_workflows_single_default", "workflows", ["is_default"],
        unique=True, sqlite_where=sa.text("is_default = 1"),
    )


def downgrade() -> None:
    op.drop_index("ux_workflows_single_default", table_name="workflows")
    op.drop_index("ix_node_runs_run_id", table_name="node_runs")
    with op.batch_alter_table("node_runs") as batch:
        batch.drop_column("run_id")
