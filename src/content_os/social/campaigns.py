"""Trusted local campaign operations; no external integrations or release actions."""

from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from content_os.persistence.tables import SocialCampaignPackageRow, SocialMetricRow, utc_now
from content_os.social.approvals import ApprovalCenter
from content_os.social.assets import AssetVault
from content_os.social.v2 import Asset, analytics_snapshot, draft_package
from content_os.studio import validate_reviewable_brief


@dataclass(frozen=True)
class DestinationDraft:
    destination: str
    title: str
    caption: str
    cta: str
    assets: tuple[Asset, ...]


class CampaignService:
    def __init__(self, vault: AssetVault) -> None:
        self.vault = vault
        self.center = ApprovalCenter(vault.engine)

    def prepare(
        self, campaign: str, revision: str, brief: dict,
        drafts: tuple[DestinationDraft, ...], *, expected_previous: str | None,
    ) -> list[dict]:
        """Coordinate supplied platform copy; registration is not approval."""
        validate_reviewable_brief(brief)
        if not drafts or len({draft.destination for draft in drafts}) != len(drafts):
            raise ValueError("Unique destination drafts required")
        packages = []
        for draft in drafts:
            for asset in draft.assets:
                self.vault.resolve(asset)
            packages.append(draft_package(
                draft.destination, brief, draft.assets,
                title=draft.title, caption=draft.caption, cta=draft.cta,
            ))
        self.center.register_revision(
            campaign, revision, brief, packages, expected_previous=expected_previous,
        )
        return packages

    def preview(
        self, token: str, revision: str, brief: dict, package: dict, approval_id: str,
    ) -> dict:
        """Require current authenticated approvals and recheck physical asset integrity."""
        self.center.preview(token, revision, brief, package, approval_id)
        for entry in package["assets"]:
            self.vault.resolve(Asset(**entry))
        return self.center.preview(token, revision, brief, package, approval_id) | {
            "asset_bytes_verified": True,
        }

    def record_metrics(
        self, token: str, revision: str, destination: str, period: str,
        metrics: dict[str, int],
    ) -> str:
        """Store manual observations only; never infer publication or fetch platform data."""
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            reviewer = self.center._authorized(session, token)
            snapshot = analytics_snapshot(destination, period, metrics)
            if len(period) > 100:
                raise ValueError("Reporting period too long")
            if session.get(SocialCampaignPackageRow, (revision, destination)) is None:
                raise ValueError("Destination not registered for revision")
            identifier = str(uuid4())
            session.add(SocialMetricRow(
                id=identifier, revision=revision, destination=destination,
                period=period, metrics=snapshot["metrics"], reviewer=reviewer, created_at=utc_now(),
            ))
            return identifier

    def metrics_history(self, token: str, revision: str) -> list[dict]:
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            self.center._authorized(session, token)
            rows = session.scalars(
                select(SocialMetricRow).where(SocialMetricRow.revision == revision)
                .order_by(SocialMetricRow.created_at, SocialMetricRow.id)
            )
            return [
                analytics_snapshot(row.destination, row.period, row.metrics)
                | {"id": row.id, "revision": row.revision,
                   "created_at": row.created_at.isoformat(), "reviewer": row.reviewer}
                for row in rows
            ]
