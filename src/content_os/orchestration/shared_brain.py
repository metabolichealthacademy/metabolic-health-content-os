"""Read-only shared planning context for a new editorial revision."""

from content_os.social.growth import GrowthAgent


class CampaignSharedBrain:
    """The analytics handoff informs planning, not approval or publication."""

    def __init__(self, growth: GrowthAgent) -> None:
        self.growth = growth

    def planning_context(self, token: str, revision: str, handoff_id: str) -> dict:
        handoff = self.growth.feedback(token, revision, handoff_id)
        return {
            "based_on_revision": revision,
            "growth_handoff": handoff,
            "requires_new_revision": True,
            "requires_human_review": True,
            "publish_enabled": False,
        }
