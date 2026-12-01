"""Local durable handoff store for synthetic or screened educational metadata only.

Not an authenticated service. Keep the database outside the public repository.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

from content_os.studio import Handoff, fingerprint


class DurableHandoffs:
    """Persist immutable non-production task results across process restarts."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS handoffs ("
                "task TEXT NOT NULL, owner TEXT NOT NULL, input_hash TEXT NOT NULL, "
                "result TEXT NOT NULL, PRIMARY KEY (task, owner, input_hash))"
            )

    def complete(self, task: str, owner: str, inputs: object, result: str) -> Handoff:
        if task not in {"research", "evidence", "content", "visual", "safety"}:
            raise PermissionError("Only draft-stage handoffs are supported")
        if not owner.strip():
            raise ValueError("Owner required")
        entry = Handoff(task, owner, fingerprint(inputs), result)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO handoffs VALUES (?, ?, ?, ?) "
                "ON CONFLICT(task, owner, input_hash) DO NOTHING",
                (entry.task, entry.owner, entry.input_hash, entry.result),
            )
            row = db.execute(
                "SELECT result FROM handoffs WHERE task=? AND owner=? AND input_hash=?",
                (entry.task, entry.owner, entry.input_hash),
            ).fetchone()
            if row is None or row[0] != result:
                raise ValueError("Conflicting handoff; use a new input revision")
        return entry

    def lookup(self, task: str, owner: str, inputs: object) -> Handoff | None:
        key = fingerprint(inputs)
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT result FROM handoffs WHERE task=? AND owner=? AND input_hash=?",
                (task, owner, key),
            ).fetchone()
        return None if row is None else Handoff(task, owner, key, row[0])
