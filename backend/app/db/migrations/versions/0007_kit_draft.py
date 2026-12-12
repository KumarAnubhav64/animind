"""Persist a scene's ready diagram (kit draft) planned with the storyboard, and the
storyboard's video title (shown in the intro instead of the raw prompt)."""

from alembic import op
import sqlalchemy as sa

revision = "0007_kit_draft"
down_revision = "0006_equation_shots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scenes", sa.Column("kit_draft", sa.JSON(), nullable=True))
    op.add_column("projects", sa.Column("title", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.drop_column("title")
    with op.batch_alter_table("scenes") as batch:
        batch.drop_column("kit_draft")
