from datetime import date, datetime

import pytest

from content_os.agents.discovery import DiscoveryRegistry
from content_os.agents.research import ResearchAgent
from content_os.models.evidence import ClaimCandidate
from content_os.models.workflow import Workflow, WorkflowStage, WorkflowStatus
from content_os.orchestration.orchestrator import InvalidTransitionError, Orchestrator


def test_default_intake_disabled() -> None:
    agent = ResearchAgent()
    assert agent.discovery.verification_requests() == ()
    with pytest.raises(PermissionError):
        agent.discovery.ingest("diabesity", observed_on=date(2026, 12, 9))


def test_deduplication_retains_distinct_provenance() -> None:
    registry = DiscoveryRegistry(enabled=True)
    first = date(2026, 12, 8)
    second = date(2026, 12, 9)
    assert registry.ingest("  DIABESITY ", observed_on=first) == "DM-001"
    registry.ingest("diabesity", observed_on=first)
    registry.ingest("Obesity and type 2 diabetes", observed_on=second)
    request, = registry.verification_requests()
    assert request.topic_id == "DM-001"
    assert request.topic == "obesity and type 2 diabetes"
    assert request.status == "unverified"
    assert len(request.provenance) == 2
    assert request.provenance[0].observed_on == first
    assert request.provenance[1].observed_on == second
    assert all(item.platform == "VuMedi" for item in request.provenance)


@pytest.mark.parametrize("label", ["unknown", "", "x" * 201, None])
def test_unreviewed_metadata_rejected(label: str) -> None:
    registry = DiscoveryRegistry(enabled=True)
    with pytest.raises(ValueError):
        registry.ingest(label, observed_on=date(2026, 12, 9))
    assert registry.verification_requests() == ()


def test_invalid_date_rejected() -> None:
    registry = DiscoveryRegistry(enabled=True)
    with pytest.raises(ValueError):
        registry.ingest("diabesity", observed_on=datetime(2026, 12, 9))


def test_discovery_cannot_support_claim_or_bypass_review() -> None:
    agent = ResearchAgent(discovery_enabled=True)
    topic_id = agent.discovery.ingest("diabesity", observed_on=date(2026, 12, 9))
    workflow = Workflow(
        topic="Diabetes education",
        audience="general public",
        sources=[],
        claims=[ClaimCandidate(text="An unverified claim.", source_ids=[topic_id])],
    )
    orchestrator = Orchestrator()
    orchestrator.agents[WorkflowStage.RESEARCH] = agent
    orchestrator.advance(workflow)
    assert workflow.artifacts["research"]["sources"] == []
    orchestrator.advance(workflow)
    assert not workflow.artifacts["evidence"]["claims"][0]["structurally_supported"]
    with pytest.raises(InvalidTransitionError):
        orchestrator.approve(workflow, actor_id="reviewer")
    orchestrator.advance(workflow)
    orchestrator.advance(workflow)
    assert workflow.status == WorkflowStatus.REVISION_REQUIRED
