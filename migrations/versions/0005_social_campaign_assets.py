"""Persist private asset metadata and manual campaign analytics."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "social_assets",
        sa.Column("asset_id", sa.String(128), primary_key=True),
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("license_note", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "social_metrics",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "revision", sa.String(128),
            sa.ForeignKey("social_revisions.revision", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("destination", sa.String(64), nullable=False),
        sa.Column("period", sa.String(100), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "social_campaign_packages",
        sa.Column(
            "revision", sa.String(128),
            sa.ForeignKey("social_revisions.revision", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("destination", sa.String(64), primary_key=True),
        sa.Column("package_hash", sa.String(64), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("social_campaign_packages")
    op.drop_table("social_metrics")
    op.drop_table("social_assets")
