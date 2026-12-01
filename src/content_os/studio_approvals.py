"""Offline approval ledger with a password-authenticated owner.

No HTTP endpoints or external action authorization. Use only private local storage.
"""

import hashlib
import hmac
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from content_os.studio import fingerprint

ITERATIONS = 600_000
GATES = ("script", "export", "publish")


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)


class ApprovalCenter:
    """Single-owner offline ledger; every decision requires fresh authentication."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS owner ("
                "id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL, "
                "salt BLOB NOT NULL, digest BLOB NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS decisions ("
                "id INTEGER PRIMARY KEY, project TEXT NOT NULL, gate TEXT NOT NULL, "
                "revision TEXT NOT NULL, snapshot TEXT NOT NULL, "
                "actor TEXT NOT NULL, decision TEXT NOT NULL, timestamp TEXT NOT NULL)"
            )

    def initialize_owner(self, name: str, password: str) -> None:
        """One-time trusted local setup, never exposed as a public endpoint."""
        if not name.strip() or len(password) < 16:
            raise ValueError("Owner name and password of at least 16 characters required")
        salt = secrets.token_bytes(32)
        with closing(sqlite3.connect(self.path)) as db, db:
            cursor = db.execute(
                "INSERT INTO owner VALUES (1, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
                (name, salt, _derive(password, salt)),
            )
            if cursor.rowcount != 1:
                raise PermissionError("Owner already initialized")

    @staticmethod
    def _authenticate(db: sqlite3.Connection, password: str) -> str:
        row = db.execute("SELECT name, salt, digest FROM owner WHERE id=1").fetchone()
        if row is None or not hmac.compare_digest(_derive(password, row[1]), row[2]):
            raise PermissionError("Owner authentication required")
        return row[0]

    def record(
        self, *, project: str, gate: str, revision: str, snapshot: object,
        decision: str, password: str
    ) -> None:
        """Record an explicit decision. Never triggers a release action."""
        if gate not in GATES or decision not in ("approve", "reject"):
            raise ValueError("Invalid gate or decision")
        if not project.strip() or not revision.strip():
            raise ValueError("Project and revision required")
        digest = fingerprint(snapshot)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            actor = self._authenticate(db, password)
            db.execute(
                "INSERT INTO decisions "
                "(project, gate, revision, snapshot, actor, decision, timestamp) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project, gate, revision, digest, actor, decision, datetime.now(UTC).isoformat()),
            )

    def is_approved(
        self, *, project: str, gate: str, revision: str, snapshot: object
    ) -> bool:
        """Check most recent decision for this project and gate; not release authority."""
        if gate not in GATES:
            raise ValueError("Invalid gate")
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT revision, snapshot, decision FROM decisions "
                "WHERE project=? AND gate=? ORDER BY id DESC LIMIT 1",
                (project, gate),
            ).fetchone()
        return row == (revision, fingerprint(snapshot), "approve")
