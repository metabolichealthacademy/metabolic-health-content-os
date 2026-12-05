"""Add immutable social revision and retirement ledgers."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TABLES = (
    "social_approvals", "social_revocations", "social_revisions",
    "social_reviewer_retirements",
)


def upgrade() -> None:
    op.create_table(
        "social_revisions",
        sa.Column("revision", sa.String(128), primary_key=True),
        sa.Column("campaign", sa.String(128), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("brief_hash", sa.String(64), nullable=False),
        sa.Column("package_hashes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("campaign", "sequence", name="uq_social_revision_sequence"),
    )
    op.create_table(
        "social_reviewer_retirements",
        sa.Column("reviewer", sa.String(128), primary_key=True),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        op.execute(
            "CREATE FUNCTION social_reject_mutation() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN RAISE EXCEPTION 'Immutable social audit ledger'; END; $$"
        )
    for table in TABLES:
        if dialect == "sqlite":
            for action in ("UPDATE", "DELETE"):
                op.execute(
                    f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
                    "BEGIN SELECT RAISE(ABORT, 'Immutable social audit ledger'); END"
                )
        elif dialect == "postgresql":
            op.execute(
                f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE OR TRUNCATE "
                f"ON {table} FOR EACH STATEMENT EXECUTE FUNCTION social_reject_mutation()"
            )
        else:
            raise RuntimeError("Unsupported social audit database")


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    for table in TABLES:
        if dialect == "sqlite":
            for action in ("update", "delete"):
                op.execute(f"DROP TRIGGER {table}_no_{action}")
        elif dialect == "postgresql":
            op.execute(f"DROP TRIGGER {table}_immutable ON {table}")
    if dialect == "postgresql":
        op.execute("DROP FUNCTION social_reject_mutation()")
    op.drop_table("social_reviewer_retirements")
    op.drop_table("social_revisions")
