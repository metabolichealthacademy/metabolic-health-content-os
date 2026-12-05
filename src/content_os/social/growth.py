"""Offline growth intelligence. Never changes approved content or publishes."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from content_os.persistence.tables import (
    GrowthHandoffRow,
    SocialMetricRow,
    SocialReviewerRetirementRow,
    SocialRevisionRow,
    utc_now,
)
from content_os.social.approvals import ApprovalCenter, reviewer_entries
from content_os.social.v2 import analytics_snapshot
from content_os.studio import fingerprint

RULESET = "growth-v1"
ENGAGEMENT = ("likes", "comments", "shares", "saves")
READINESS = ("educational_offer", "consent_flow", "rights_review", "policy_review")


class GrowthAgent:
    """Use exact manual observations; no network calls or eligibility promises."""

    def __init__(self, center: ApprovalCenter) -> None:
        self.center = center

    @staticmethod
    def _current(session: Session, revision: str) -> SocialRevisionRow:
        row = session.get(SocialRevisionRow, revision)
        if row is None:
            raise ValueError("Unknown revision")
        latest = session.scalar(
            select(SocialRevisionRow.revision)
            .where(SocialRevisionRow.campaign == row.campaign)
            .order_by(SocialRevisionRow.sequence.desc()).limit(1)
        )
        if latest != revision:
            raise PermissionError("Superseded revision")
        return row

    @staticmethod
    def _compare(before: dict, after: dict) -> dict:
        changes = {}
        for key in sorted(before.keys() & after.keys()):
            old, new = before[key], after[key]
            changes[key] = {
                "previous": old, "current": new, "delta": new - old,
                "percent_change": round(100 * (new - old) / old, 2) if old else None,
            }
        return changes

    @staticmethod
    def _latest(session: Session, revision: str, periods: list[str]) -> dict:
        observations = session.scalars(
            select(SocialMetricRow)
            .where(SocialMetricRow.revision == revision)
            .where(SocialMetricRow.period.in_(periods))
            .order_by(SocialMetricRow.created_at, SocialMetricRow.id)
        ).all()
        latest = {}
        for observation in observations:
            analytics_snapshot(observation.destination, observation.period, observation.metrics)
            latest[(observation.destination, observation.period)] = observation
        return latest

    @staticmethod
    def _observation_hashes(latest: dict) -> dict:
        return {
            item.id: fingerprint({
                "destination": item.destination, "period": item.period,
                "metrics": item.metrics, "revision": item.revision,
                "reviewer": item.reviewer,
            })
            for item in latest.values()
        }

    def analyze(
        self, token: str, revision: str, previous_period: str, current_period: str,
        readiness: dict[str, bool], *, comparable_periods: bool,
    ) -> dict:
        """Caller attests same-duration periods and unchanged metric definitions."""
        if (
            not previous_period.strip() or not current_period.strip()
            or len(previous_period) > 100 or len(current_period) > 100
            or previous_period.strip() == current_period.strip() or comparable_periods is not True
        ):
            raise ValueError("Distinct comparable periods required")
        if set(readiness) != set(READINESS) or any(type(v) is not bool for v in readiness.values()):
            raise ValueError("Complete manual readiness checklist required")
        with Session(self.center.engine) as session, session.begin():
            self.center._serialize(session)
            reviewer = self.center._authorized(session, token)
            row = self._current(session, revision)
            latest = self._latest(session, revision, [previous_period, current_period])
            comparisons = []
            recommendations = []
            for destination in sorted({key[0] for key in latest}):
                before = latest.get((destination, previous_period))
                after = latest.get((destination, current_period))
                if before is None or after is None:
                    recommendations.append({
                        "destination": destination,
                        "action": "Collect both comparable periods before drawing conclusions.",
                    })
                    continue
                changes = self._compare(before.metrics, after.metrics)
                comparisons.append({
                    "destination": destination, "previous_id": before.id,
                    "current_id": after.id, "changes": changes,
                })
                engagement = {k: changes[k] for k in ENGAGEMENT if k in changes}
                improved = any(item["delta"] > 0 for item in engagement.values())
                if not engagement:
                    action = "Collect comparable engagement metrics before recommending changes."
                elif improved:
                    action = (
                        "Consider another evidence-reviewed educational draft; "
                        "test whether engagement improvement repeats."
                    )
                else:
                    action = (
                        "Review clarity and accessibility of the opening; "
                        "test one change in a new revision."
                    )
                recommendations.append({"destination": destination, "action": action})
            if not comparisons:
                recommendations.append({
                    "destination": None, "action": "Insufficient paired observations.",
                })
            snapshot = {
                "campaign": row.campaign, "revision": revision, "ruleset": RULESET,
                "previous_period": previous_period, "current_period": current_period,
                "source": "manual_unverified", "comparable_periods_attested": True,
                "observation_ids": sorted(item.id for item in latest.values()),
                "observation_hashes": self._observation_hashes(latest),
                "comparisons": comparisons, "recommendations": recommendations,
                "readiness": {
                    "manual_checklist": dict(readiness),
                    "completed": sum(readiness.values()), "total": len(READINESS),
                    "platform_eligibility": "not_verified",
                    "revenue_forecast": None,
                },
                "limitations": [
                    "No cross-platform ranking or causal inference.",
                    "Repeated observations replace earlier period values, not sum them.",
                    "No watch-time or conversion estimates from missing data.",
                    "All suggestions require fresh evidence and human review.",
                ],
                "publish_enabled": False, "paid_api_enabled": False,
            }
            identity = fingerprint({"snapshot": snapshot, "reviewer": reviewer})
            existing = session.get(GrowthHandoffRow, identity)
            if existing is not None and (
                existing.snapshot != snapshot or existing.reviewer != reviewer
                or existing.revision != revision or existing.campaign != row.campaign
                or existing.ruleset != RULESET
            ):
                raise PermissionError("Growth handoff integrity check failed")
            if existing is None:
                session.add(GrowthHandoffRow(
                    id=identity, campaign=row.campaign, revision=revision,
                    reviewer=reviewer, ruleset=RULESET, snapshot=snapshot, created_at=utc_now(),
                ))
            return {"handoff_id": identity, **snapshot}

    def feedback(self, token: str, revision: str, handoff_id: str) -> dict:
        """Read-only Shared Brain handoff for the current revision."""
        with Session(self.center.engine) as session, session.begin():
            self.center._serialize(session)
            self.center._authorized(session, token)
            current = self._current(session, revision)
            row = session.get(GrowthHandoffRow, handoff_id)
            if (
                row is None or row.revision != revision or row.ruleset != RULESET
                or row.campaign != current.campaign
            ):
                raise PermissionError("Current growth handoff required")
            if fingerprint({"snapshot": row.snapshot, "reviewer": row.reviewer}) != handoff_id:
                raise PermissionError("Growth handoff integrity check failed")
            if row.reviewer not in reviewer_entries():
                raise PermissionError("Growth report author no longer authorized")
            if session.get(SocialReviewerRetirementRow, row.reviewer) is not None:
                raise PermissionError("Growth report author retired")
            latest = self._latest(session, revision, [
                row.snapshot["previous_period"], row.snapshot["current_period"],
            ])
            if self._observation_hashes(latest) != row.snapshot["observation_hashes"]:
                raise PermissionError("Analytics changed; generate fresh feedback")
            return {
                "task": "growth", "revision": revision, "input_hash": handoff_id,
                "result": row.snapshot, "advisory_only": True,
            }
