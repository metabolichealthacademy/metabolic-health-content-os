import json
from hashlib import sha256

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from content_os.orchestration.shared_brain import CampaignSharedBrain
from content_os.persistence.database import build_engine, initialize_database
from content_os.persistence.tables import GrowthHandoffRow
from content_os.social.approvals import ApprovalCenter
from content_os.social.assets import AssetVault
from content_os.social.campaigns import CampaignService, DestinationDraft
from content_os.social.growth import READINESS, GrowthAgent
from content_os.studio import production_brief

TOKEN = "g" * 48


@pytest.fixture
def growth_setup(tmp_path, monkeypatch):
    engine = build_engine(f"sqlite:///{tmp_path / 'growth.db'}")
    initialize_database(engine)
    monkeypatch.setenv("MHA_REVIEWER_DIGESTS", json.dumps({
        "reviewer": sha256(TOKEN.encode()).hexdigest(),
    }))
    vault = AssetVault(engine, tmp_path / "vault")
    source = tmp_path / "fixture"
    source.write_bytes(b"synthetic fixture")
    asset = vault.ingest("master", source, "video", "test license")
    brief = production_brief("Topic", ["short"], ["source"], dustin=True)
    brief.update(
        script="script", storyboard="storyboard", asset_licenses="authorized",
        safety_review="reviewed", claim_map={"claim": ["source"]},
    )
    service = CampaignService(vault)
    drafts = tuple(
        DestinationDraft(key, "Title", "Caption", "Learn", (asset,))
        for key in ("youtube", "instagram")
    )
    service.prepare("campaign", "rev1", brief, drafts, expected_previous=None)
    yield service, brief, drafts
    engine.dispose()


def test_growth_comparison_and_persistent_handoff(growth_setup):
    service, _, _ = growth_setup
    service.record_metrics(TOKEN, "rev1", "youtube", "week1", {"views": 10, "likes": 0})
    before = service.record_metrics(
        TOKEN, "rev1", "youtube", "week1", {"views": 20, "likes": 0},
    )
    after = service.record_metrics(
        TOKEN, "rev1", "youtube", "week2", {"views": 30, "likes": 3, "shares": 2},
    )
    service.record_metrics(TOKEN, "rev1", "instagram", "week2", {"views": 100})
    readiness = dict.fromkeys(READINESS, False)
    readiness["rights_review"] = True
    agent = GrowthAgent(service.center)
    report = agent.analyze(TOKEN, "rev1", "week1", "week2", readiness, comparable_periods=True)
    comparison = report["comparisons"][0]
    assert len(report["comparisons"]) == 1
    assert comparison["previous_id"] == before and comparison["current_id"] == after
    assert comparison["changes"]["views"]["percent_change"] == 50
    assert comparison["changes"]["likes"]["percent_change"] is None
    assert "shares" not in comparison["changes"]
    assert report["readiness"]["completed"] == 1
    assert report["readiness"]["platform_eligibility"] == "not_verified"
    assert not report["publish_enabled"]
    reopened = GrowthAgent(ApprovalCenter(service.vault.engine))
    duplicate = reopened.analyze(
        TOKEN, "rev1", "week1", "week2", readiness, comparable_periods=True,
    )
    assert duplicate["handoff_id"] == report["handoff_id"]
    context = CampaignSharedBrain(reopened).planning_context(
        TOKEN, "rev1", report["handoff_id"],
    )
    assert context["requires_new_revision"] and context["requires_human_review"]
    assert context["growth_handoff"]["result"] == report_without_id(report)


def report_without_id(report):
    return {key: value for key, value in report.items() if key != "handoff_id"}


def test_growth_rejects_invalid_or_stale_access(growth_setup):
    service, brief, drafts = growth_setup
    agent = GrowthAgent(service.center)
    readiness = dict.fromkeys(READINESS, False)
    for previous, current, comparable, flags in (
        ("", "week2", True, readiness),
        ("week1", "week1", True, readiness),
        ("week1", "week2", False, readiness),
        ("week1", "week2", True, {}),
    ):
        with pytest.raises(ValueError):
            agent.analyze(
                TOKEN, "rev1", previous, current, flags, comparable_periods=comparable,
            )
    with pytest.raises(PermissionError):
        agent.analyze("bad", "rev1", "week1", "week2", readiness, comparable_periods=True)
    with pytest.raises(ValueError):
        agent.analyze(TOKEN, "unknown", "week1", "week2", readiness, comparable_periods=True)
    report = agent.analyze(TOKEN, "rev1", "week1", "week2", readiness, comparable_periods=True)
    assert not report["comparisons"]
    with pytest.raises(PermissionError):
        agent.feedback(TOKEN, "rev1", "missing")
    service.prepare("campaign", "rev2", brief, drafts, expected_previous="rev1")
    with pytest.raises(PermissionError):
        agent.feedback(TOKEN, "rev1", report["handoff_id"])
    with pytest.raises(PermissionError):
        agent.feedback(TOKEN, "rev2", report["handoff_id"])
    service.center.retire_reviewer("reviewer", "retired")
    with pytest.raises(PermissionError):
        agent.analyze(TOKEN, "rev2", "week1", "week2", readiness, comparable_periods=True)


def test_corrected_metrics_invalidate_feedback(growth_setup):
    service, _, _ = growth_setup
    agent = GrowthAgent(service.center)
    flags = dict.fromkeys(READINESS, True)
    service.record_metrics(TOKEN, "rev1", "youtube", "a", {"views": 10})
    service.record_metrics(TOKEN, "rev1", "youtube", "b", {"views": 5})
    report = agent.analyze(TOKEN, "rev1", "a", "b", flags, comparable_periods=True)
    assert report["comparisons"][0]["changes"]["views"]["percent_change"] == -50
    assert "Collect comparable engagement" in report["recommendations"][0]["action"]
    assert report["readiness"]["platform_eligibility"] == "not_verified"
    assert report["readiness"]["revenue_forecast"] is None
    service.record_metrics(TOKEN, "rev1", "youtube", "b", {"views": 20})
    with pytest.raises(PermissionError, match="Analytics changed"):
        agent.feedback(TOKEN, "rev1", report["handoff_id"])
    revised = agent.analyze(TOKEN, "rev1", "a", "b", flags, comparable_periods=True)
    assert revised["handoff_id"] != report["handoff_id"]
    assert revised["comparisons"][0]["changes"]["views"]["percent_change"] == 100


def test_growth_handoff_integrity_and_author_retirement(growth_setup, monkeypatch):
    service, _, _ = growth_setup
    agent = GrowthAgent(service.center)
    flags = dict.fromkeys(READINESS, False)
    report = agent.analyze(TOKEN, "rev1", "a", "b", flags, comparable_periods=True)
    identifier = report["handoff_id"]
    with Session(service.vault.engine) as session, session.begin():
        row = session.scalar(select(GrowthHandoffRow).where(GrowthHandoffRow.id == identifier))
        row.snapshot = {**row.snapshot, "publish_enabled": True}
    with pytest.raises(PermissionError, match="integrity"):
        agent.feedback(TOKEN, "rev1", identifier)
    with pytest.raises(PermissionError, match="integrity"):
        agent.analyze(TOKEN, "rev1", "a", "b", flags, comparable_periods=True)
    fresh = agent.analyze(TOKEN, "rev1", "c", "d", flags, comparable_periods=True)
    other = "h" * 48
    monkeypatch.setenv("MHA_REVIEWER_DIGESTS", json.dumps({
        "reviewer": sha256(TOKEN.encode()).hexdigest(),
        "other": sha256(other.encode()).hexdigest(),
    }))
    service.center.retire_reviewer("reviewer", "retired")
    with pytest.raises(PermissionError, match="author retired"):
        agent.feedback(other, "rev1", fresh["handoff_id"])
