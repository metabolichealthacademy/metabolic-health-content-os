"""Persist exact social approval decisions and revocations."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "social_approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("revision", sa.String(128), nullable=False),
        sa.Column("gate", sa.String(16), nullable=False),
        sa.Column("snapshot_hash", sa.String(64), nullable=False),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column(
            "parent_id", sa.String(36),
            sa.ForeignKey("social_approvals.id", ondelete="RESTRICT"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "social_revocations",
        sa.Column(
            "approval_id", sa.String(36),
            sa.ForeignKey("social_approvals.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("social_revocations")
    op.drop_table("social_approvals")
