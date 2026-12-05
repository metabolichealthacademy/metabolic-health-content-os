from pathlib import Path
from runpy import run_path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from content_os.persistence.database import build_engine


def test_audit_migration_blocks_mutation(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'audit.db'}")
    versions = Path(__file__).resolve().parents[1] / "migrations" / "versions"
    old = run_path(str(versions / "0003_social_approvals.py"))
    new = run_path(str(versions / "0004_social_lifecycle.py"))
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        old["upgrade"]()
        new["upgrade"]()
        conn.execute(text(
            "INSERT INTO social_approvals "
            "(id, revision, gate, snapshot_hash, reviewer, created_at) "
            "VALUES ('a', 'rev1', 'script', 'hash', 'reviewer', CURRENT_TIMESTAMP)"
        ))
        conn.execute(text(
            "INSERT INTO social_revocations "
            "(approval_id, reviewer, reason, created_at) "
            "VALUES ('a', 'reviewer', 'withdrawn', CURRENT_TIMESTAMP)"
        ))
        conn.execute(text(
            "INSERT INTO social_revisions "
            "(revision, campaign, sequence, brief_hash, package_hashes, created_at) "
            "VALUES ('rev1', 'campaign', 1, 'hash', '[]', CURRENT_TIMESTAMP)"
        ))
        conn.execute(text(
            "INSERT INTO social_reviewer_retirements "
            "(reviewer, reason, created_at) VALUES ('reviewer', 'retired', CURRENT_TIMESTAMP)"
        ))
        for table, column in (
            ("social_approvals", "reviewer"),
            ("social_revocations", "reason"),
            ("social_revisions", "campaign"),
            ("social_reviewer_retirements", "reason"),
        ):
            for statement in (
                f"UPDATE {table} SET {column} = 'changed'",
                f"DELETE FROM {table}",
            ):
                with pytest.raises(IntegrityError):
                    conn.execute(text(statement))
            assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 1
        with pytest.raises(IntegrityError):
            conn.execute(text(
                "INSERT OR REPLACE INTO social_reviewer_retirements "
                "(reviewer, reason, created_at) VALUES ('reviewer', 'new', CURRENT_TIMESTAMP)"
            ))
        new["downgrade"]()
        old["downgrade"]()
    engine.dispose()
