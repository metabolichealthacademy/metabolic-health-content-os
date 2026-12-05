"""Offline approval service. Never authorizes external actions."""

import hmac
import json
import os
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from content_os.persistence.tables import SocialApprovalRow, SocialRevocationRow, utc_now
from content_os.social.v2 import review_preview
from content_os.studio import ReviewReceipt, fingerprint, validate_reviewable_brief


def authenticate(token: str) -> str:
    """Resolve a high-entropy bearer credential against server-side digest allowlist."""
    try:
        entries = json.loads(os.environ.get("MHA_REVIEWER_DIGESTS", "{}"))
        if not isinstance(entries, dict) or len(token) < 32 or len(token) > 512:
            raise ValueError
        digest = sha256(token.encode()).hexdigest()
        matches = [
            name for name, expected in entries.items()
            if isinstance(name, str) and 0 < len(name.strip()) <= 128
            and isinstance(expected, str) and len(expected) == 64
            and hmac.compare_digest(digest, expected)
        ]
        if len(matches) != 1:
            raise ValueError
        return matches[0]
    except (ValueError, TypeError) as exc:
        raise PermissionError("Reviewer authentication required") from exc


class ApprovalCenter:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @staticmethod
    def _active(
        session: Session, approval_id: str, revision: str, gate: str, snapshot: dict,
    ) -> SocialApprovalRow:
        row = session.get(SocialApprovalRow, approval_id)
        if (
            row is None or row.revision != revision or row.gate != gate
            or row.snapshot_hash != fingerprint(snapshot)
            or session.get(SocialRevocationRow, approval_id) is not None
        ):
            raise PermissionError("Active exact-revision approval required")
        return row

    @staticmethod
    def _receipt(row: SocialApprovalRow) -> ReviewReceipt:
        return ReviewReceipt(row.gate, row.snapshot_hash, row.reviewer)

    @staticmethod
    def _record(
        session: Session, reviewer: str, revision: str, gate: str,
        snapshot: dict, parent_id: str | None = None,
    ) -> str:
        if not revision.strip() or len(revision) > 128:
            raise ValueError("Revision identifier required")
        identifier = str(uuid4())
        session.add(SocialApprovalRow(
            id=identifier, revision=revision, gate=gate,
            snapshot_hash=fingerprint(snapshot), reviewer=reviewer,
            parent_id=parent_id, created_at=utc_now(),
        ))
        return identifier

    def approve_script(self, token: str, revision: str, brief: dict) -> str:
        reviewer = authenticate(token)
        validate_reviewable_brief(brief)
        with Session(self.engine) as session, session.begin():
            return self._record(session, reviewer, revision, "script", brief)

    def approve_package(
        self, token: str, revision: str, brief: dict, package: dict, script_id: str,
    ) -> str:
        reviewer = authenticate(token)
        with Session(self.engine) as session, session.begin():
            script = self._active(session, script_id, revision, "script", brief)
            review_preview(
                package, brief, self._receipt(script),
                ReviewReceipt("export", fingerprint(package), reviewer),
            )
            return self._record(session, reviewer, revision, "export", package, script_id)

    def preview(
        self, token: str, revision: str, brief: dict, package: dict, package_id: str,
    ) -> dict:
        authenticate(token)
        with Session(self.engine) as session, session.begin():
            export = self._active(session, package_id, revision, "export", package)
            script = self._active(session, export.parent_id or "", revision, "script", brief)
            return review_preview(package, brief, self._receipt(script), self._receipt(export))

    def revoke(self, token: str, approval_id: str, reason: str) -> None:
        reviewer = authenticate(token)
        if not reason.strip() or len(reason) > 500:
            raise ValueError("Revocation reason required")
        try:
            with Session(self.engine) as session, session.begin():
                row = session.get(SocialApprovalRow, approval_id)
                if row is None or row.reviewer != reviewer:
                    raise PermissionError("Only original reviewer may revoke")
                if session.get(SocialRevocationRow, approval_id) is not None:
                    raise PermissionError("Already revoked")
                session.add(SocialRevocationRow(
                    approval_id=approval_id, reviewer=reviewer,
                    reason=reason, created_at=utc_now(),
                ))
        except IntegrityError as exc:
            raise PermissionError("Concurrent revocation") from exc

    def history(self, token: str, revision: str) -> list[dict]:
        authenticate(token)
        with Session(self.engine) as session:
            rows = session.scalars(
                select(SocialApprovalRow).where(SocialApprovalRow.revision == revision)
                .order_by(SocialApprovalRow.created_at, SocialApprovalRow.id)
            )
            result = []
            for row in rows:
                revoked = session.get(SocialRevocationRow, row.id)
                result.append({
                    "id": row.id, "gate": row.gate, "reviewer": row.reviewer,
                    "snapshot_hash": row.snapshot_hash, "parent_id": row.parent_id,
                    "created_at": row.created_at.isoformat(),
                    "revocation": None if revoked is None else {
                        "reviewer": revoked.reviewer, "reason": revoked.reason,
                        "created_at": revoked.created_at.isoformat(),
                    },
                })
            return result
