"""Offline approval service. Never authorizes external actions."""

import hmac
import json
import os
import re
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import Engine, select
from sqlalchemy import text as sql_text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from content_os.persistence.tables import (
    SocialApprovalRow,
    SocialCampaignPackageRow,
    SocialReviewerRetirementRow,
    SocialRevisionRow,
    SocialRevocationRow,
    utc_now,
)
from content_os.social.v2 import review_preview
from content_os.studio import ReviewReceipt, fingerprint, validate_reviewable_brief


def _unique_entries(pairs: list[tuple[str, str]]) -> dict[str, str]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate reviewer alias")
    return result


def reviewer_entries() -> dict[str, str]:
    """Reject the entire configuration if any entry is malformed or ambiguous."""
    try:
        entries = json.loads(
            os.environ.get("MHA_REVIEWER_DIGESTS", "{}"), object_pairs_hook=_unique_entries
        )
        if not isinstance(entries, dict) or any(
            not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", name)
            or not isinstance(expected, str)
            or not re.fullmatch(r"[0-9a-f]{64}", expected)
            for name, expected in entries.items()
        ):
            raise ValueError
        if len(set(entries.values())) != len(entries):
            raise ValueError
        return entries
    except (ValueError, TypeError) as exc:
        raise PermissionError("Reviewer authentication required") from exc


def authenticate(token: str) -> str:
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]{32,512}", token):
        raise PermissionError("Reviewer authentication required")
    digest = sha256(token.encode()).hexdigest()
    for name, expected in reviewer_entries().items():
        if hmac.compare_digest(digest, expected):
            return name
    raise PermissionError("Reviewer authentication required")


class ApprovalCenter:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @staticmethod
    def _serialize(session: Session) -> None:
        """Serialize all lifecycle decisions across supported database sessions."""
        if session.get_bind().dialect.name == "sqlite":
            session.execute(sql_text("BEGIN IMMEDIATE"))
        elif session.get_bind().dialect.name == "postgresql":
            session.execute(sql_text("SELECT pg_advisory_xact_lock(721845032)"))
        else:
            raise PermissionError("Unsupported approval database")

    @staticmethod
    def _authorized(session: Session, token: str) -> str:
        reviewer = authenticate(token)
        if session.get(SocialReviewerRetirementRow, reviewer) is not None:
            raise PermissionError("Reviewer permanently retired")
        return reviewer

    @staticmethod
    def _current(
        session: Session, revision: str, brief: dict, package: dict | None = None,
    ) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", revision):
            raise ValueError("Invalid revision identifier")
        row = session.get(SocialRevisionRow, revision)
        if row is None or row.brief_hash != fingerprint(brief):
            raise PermissionError("Registered revision required")
        latest = session.scalar(
            select(SocialRevisionRow.revision)
            .where(SocialRevisionRow.campaign == row.campaign)
            .order_by(SocialRevisionRow.sequence.desc()).limit(1)
        )
        if latest != revision:
            raise PermissionError("Revision superseded")
        if package is not None and fingerprint(package) not in row.package_hashes:
            raise PermissionError("Package not registered for this revision")

    def register_revision(
        self, campaign: str, revision: str, brief: dict, packages: list[dict],
        *, expected_previous: str | None,
    ) -> None:
        """Trusted local operator operation; deliberately not exposed via HTTP."""
        for value in (campaign, revision):
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value):
                raise ValueError("Invalid campaign or revision identifier")
        validate_reviewable_brief(brief)
        brief_hash = fingerprint(brief)
        hashes = []
        for package in packages:
            digest = fingerprint(package)
            review_preview(
                package, brief, ReviewReceipt("script", brief_hash, "operator"),
                ReviewReceipt("export", digest, "operator"),
            )
            hashes.append(digest)
        if len(set(hashes)) != len(hashes) or len({p["destination"] for p in packages}) != len(
            packages
        ):
            raise ValueError("Duplicate package or destination")
        with Session(self.engine) as session, session.begin():
            self._serialize(session)
            previous = session.scalar(
                select(SocialRevisionRow).where(SocialRevisionRow.campaign == campaign)
                .order_by(SocialRevisionRow.sequence.desc()).limit(1)
            )
            if (previous.revision if previous else None) != expected_previous:
                raise PermissionError("Current revision changed")
            if session.get(SocialRevisionRow, revision) or session.scalar(
                select(SocialApprovalRow.id).where(SocialApprovalRow.revision == revision)
                .limit(1)
            ):
                raise PermissionError("Revision identifier already used")
            session.add(SocialRevisionRow(
                campaign=campaign, revision=revision,
                sequence=previous.sequence + 1 if previous else 1,
                brief_hash=brief_hash, package_hashes=hashes, created_at=utc_now(),
            ))
            session.flush()
            for package, digest in zip(packages, hashes, strict=True):
                session.add(SocialCampaignPackageRow(
                    revision=revision, destination=package["destination"], package_hash=digest,
                ))

    def retire_reviewer(self, reviewer: str, reason: str) -> None:
        """Trusted local operator operation; retirement cannot be reversed."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", reviewer):
            raise ValueError("Invalid reviewer")
        if not reason.strip() or len(reason) > 500:
            raise ValueError("Retirement reason required")
        with Session(self.engine) as session, session.begin():
            self._serialize(session)
            if session.get(SocialReviewerRetirementRow, reviewer) is not None:
                raise PermissionError("Reviewer already retired")
            session.add(SocialReviewerRetirementRow(
                reviewer=reviewer, reason=reason, created_at=utc_now(),
            ))

    @staticmethod
    def _active(
        session: Session, approval_id: str, revision: str, gate: str, snapshot: dict,
    ) -> SocialApprovalRow:
        row = session.get(SocialApprovalRow, approval_id, with_for_update=True)
        if (
            row is None or row.reviewer not in reviewer_entries()
            or session.get(SocialReviewerRetirementRow, row.reviewer) is not None
            or row.revision != revision or row.gate != gate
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
        with Session(self.engine) as session, session.begin():
            self._serialize(session)
            reviewer = self._authorized(session, token)
            validate_reviewable_brief(brief)
            self._current(session, revision, brief)
            return self._record(session, reviewer, revision, "script", brief)

    def approve_package(
        self, token: str, revision: str, brief: dict, package: dict, script_id: str,
    ) -> str:
        with Session(self.engine) as session, session.begin():
            self._serialize(session)
            reviewer = self._authorized(session, token)
            self._current(session, revision, brief, package)
            script = self._active(session, script_id, revision, "script", brief)
            review_preview(
                package, brief, self._receipt(script),
                ReviewReceipt("export", fingerprint(package), reviewer),
            )
            return self._record(session, reviewer, revision, "export", package, script_id)

    def preview(
        self, token: str, revision: str, brief: dict, package: dict, package_id: str,
    ) -> dict:
        with Session(self.engine) as session, session.begin():
            self._serialize(session)
            self._authorized(session, token)
            self._current(session, revision, brief, package)
            export = self._active(session, package_id, revision, "export", package)
            script = self._active(session, export.parent_id or "", revision, "script", brief)
            return review_preview(
                package, brief, self._receipt(script), self._receipt(export),
            ) | {"asset_bytes_verified": False}

    def revoke(self, token: str, approval_id: str, reason: str) -> None:
        if not reason.strip() or len(reason) > 500:
            raise ValueError("Revocation reason required")
        try:
            with Session(self.engine) as session, session.begin():
                self._serialize(session)
                reviewer = self._authorized(session, token)
                row = session.get(SocialApprovalRow, approval_id, with_for_update=True)
                if row is None or row.reviewer != reviewer:
                    raise PermissionError("Only original reviewer may revoke")
                if session.get(SocialRevocationRow, approval_id) is not None:
                    raise PermissionError("Already revoked")
                session.add(SocialRevocationRow(
                    approval_id=approval_id, reviewer=reviewer,
                    reason=reason, created_at=utc_now(),
                ))
        except (IntegrityError, OperationalError) as exc:
            raise PermissionError("Concurrent revocation") from exc

    def history(self, token: str, revision: str) -> list[dict]:
        with Session(self.engine) as session, session.begin():
            self._serialize(session)
            self._authorized(session, token)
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
