import pytest

from content_os.agents import ContentAgent, EvidenceAgent, ResearchAgent, SafetyAgent
from content_os.models.workflow import Workflow, WorkflowStage
from content_os.orchestration.orchestrator import InvalidTransitionError
from content_os.orchestration.studio_offline import OfflineStudio
from content_os.studio_store import DurableHandoffs


def sample():
    return Workflow(
        topic="Synthetic education topic", audience="general public", sources=[], claims=[]
    )


def test_reuse_across_instances_and_independent_safety(tmp_path, monkeypatch):
    path = tmp_path / "handoffs.sqlite3"
    counts = {}
    for cls in (ResearchAgent, EvidenceAgent, ContentAgent, SafetyAgent):
        original = cls.run

        def counted(self, workflow, original=original, cls=cls):
            counts[cls] = counts.get(cls, 0) + 1
            return original(self, workflow)

        monkeypatch.setattr(cls, "run", counted)

    for _ in range(2):
        studio = OfflineStudio(DurableHandoffs(path))
        workflow = sample()
        for _ in range(4):
            studio.advance(workflow)
        assert workflow.artifacts["safety"]["approved"] is False
    assert counts == {ResearchAgent: 1, EvidenceAgent: 1, ContentAgent: 1, SafetyAgent: 2}

    revised = sample()
    revised.topic = "Different synthetic topic"
    OfflineStudio(DurableHandoffs(path)).advance(revised)
    assert counts[ResearchAgent] == 2


@pytest.mark.parametrize("stage", [
    WorkflowStage.PRODUCTION,
    WorkflowStage.HUMAN_REVIEW,
    WorkflowStage.COMPLETED,
])
def test_offline_stops_before_release(tmp_path, stage):
    studio = OfflineStudio(DurableHandoffs(tmp_path / "handoffs.sqlite3"))
    workflow = sample()
    workflow.stage = stage
    with pytest.raises(InvalidTransitionError, match="stops before production"):
        studio.advance(workflow)
