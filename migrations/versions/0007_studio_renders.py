"""Persist exact private render snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "studio_renders",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "revision", sa.String(128),
            sa.ForeignKey("social_revisions.revision", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("studio_renders")
