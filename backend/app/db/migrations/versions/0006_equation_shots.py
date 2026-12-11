"""Persist Director equation shots for each scene."""

from alembic import op
import sqlalchemy as sa

revision = "0006_equation_shots"
down_revision = "0005_run_ids"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scenes", sa.Column("equation_shots", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("scenes", "equation_shots")
