"""Persist advisory growth reports with exact-input identity."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "growth_handoffs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("campaign", sa.String(128), nullable=False),
        sa.Column(
            "revision", sa.String(128),
            sa.ForeignKey("social_revisions.revision", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column("ruleset", sa.String(32), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("growth_handoffs")
