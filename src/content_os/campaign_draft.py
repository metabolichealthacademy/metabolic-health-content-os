"""Offline topic-to-campaign drafting from supplied evidence, never auto-approval."""

from content_os.agents import ContentAgent, EvidenceAgent, ResearchAgent, SafetyAgent
from content_os.models.workflow import Workflow, WorkflowCreate
from content_os.multiscene import DESTINATIONS, platform_metadata, validate_plan
from content_os.social.campaigns import CampaignService, DestinationDraft
from content_os.social.v2 import Asset
from content_os.studio import SharedBrain, production_brief


def prepare_campaign(
    service: CampaignService, token: str, campaign: str, revision: str,
    intake: WorkflowCreate, plan: dict, assets: tuple[Asset, ...],
    destinations: list[str], *, expected_previous: str | None, dustin: bool,
    narration: dict | None = None,
) -> dict:
    """Trusted local operator only. References and narration require human verification."""
    from dataclasses import asdict

    from sqlalchemy.orm import Session

    with Session(service.vault.engine) as session, session.begin():
        service.center._serialize(session)
        service.center._authorized(session, token)
    if not destinations or len(set(destinations)) != len(destinations):
        raise ValueError("Unique destinations required")
    if not set(destinations) <= set(DESTINATIONS):
        raise ValueError("Unsupported destination")
    if not intake.claims or not intake.sources:
        raise ValueError("Supply evidence and claims")
    workflow = Workflow(**intake.model_dump())
    brain = SharedBrain()
    for agent in (ResearchAgent(), EvidenceAgent(), ContentAgent(), SafetyAgent()):
        inputs = {"intake": intake.model_dump(mode="json"), "prior": workflow.artifacts.copy()}
        output = agent.run(workflow)
        brain.complete(agent.stage.value, "studio", inputs, output.model_dump_json())
        workflow.artifacts[agent.stage.value] = output.model_dump(mode="json")
    evidence = workflow.artifacts["evidence"]
    safety = workflow.artifacts["safety"]
    if not safety["approved"] or not all(
        claim["structurally_supported"] for claim in evidence["claims"]
    ):
        raise PermissionError("Evidence or safety gate failed")
    entries = {asset.asset_id: asdict(asset) for asset in assets}
    validate_plan(plan, entries)
    # Caption text must be drawn from supplied supported claims, not invented by the renderer.
    claims = {claim["text"]: claim["source_ids"] for claim in evidence["claims"]}
    if any(scene["caption"] not in claims for scene in plan["scenes"]):
        raise ValueError("Scene captions must match supplied supported claims exactly")
    brief = production_brief(intake.topic, ["short"], sorted({
        ref for refs in claims.values() for ref in refs
    }), dustin=dustin)
    brief.update(
        script=workflow.artifacts["content"]["body"],
        storyboard="Ordered timed scenes; human must verify narration and on-screen alignment.",
        asset_licenses="Local operator supplied; human verification required.",
        safety_review="Automated structural checks passed; clinical review required.",
        claim_map=claims, media_plan=plan,
        sources=[source.model_dump(mode="json") for source in intake.sources],
        agent_artifacts=workflow.artifacts,
    )
    ctas = {
        "youtube": "Explore the educational series.",
        "instagram": "Save this educational explanation.",
        "facebook": "Share this educational explanation.",
        "tiktok": "Learn more about metabolic health.",
    }
    brief["platform_metadata"] = {
        destination: {
            "title": intake.topic,
            "caption": workflow.artifacts["content"]["body"] + "\n\n"
            + brief["written_disclaimer"]
            + ("\nDustin Beck is an AI educational presenter, not a physician." if dustin else ""),
            "cta": ctas[destination],
        }
        for destination in destinations
    }
    if narration is not None:
        brief["narration"] = narration
    metadata = platform_metadata(brief)
    drafts = tuple(
        DestinationDraft(destination, assets=assets, **metadata[destination])
        for destination in destinations
    )
    packages = service.prepare(
        campaign, revision, brief, drafts, expected_previous=expected_previous,
    )
    return {
        "revision": revision, "brief": brief, "packages": packages,
        "requires_human_review": True, "publish_enabled": False,
    }
