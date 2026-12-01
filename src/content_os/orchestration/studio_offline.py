"""Explicitly offline orchestration for synthetic or screened educational inputs."""

from pydantic import BaseModel

from content_os.agents import ContentAgent, EvidenceAgent, ResearchAgent, SafetyAgent
from content_os.agents.base import BaseAgent
from content_os.models.content import ContentDraft
from content_os.models.evidence import EvidenceOutput, ResearchOutput
from content_os.models.workflow import Workflow, WorkflowStage
from content_os.orchestration.orchestrator import InvalidTransitionError, Orchestrator
from content_os.studio_store import DurableHandoffs

# Bump whenever deterministic agent behavior or input/output contracts change.
CACHE_REVISION = "offline-v1"


class CachedDraftAgent(BaseAgent):
    """Reuse exact draft-stage results; safety and release are never cached here."""

    def __init__(
        self, agent: BaseAgent, output_type: type[BaseModel], store: DurableHandoffs
    ) -> None:
        self.agent = agent
        self.stage = agent.stage
        self.output_type = output_type
        self.store = store

    def run(self, workflow: Workflow) -> BaseModel:
        inputs = {
            "cache_revision": CACHE_REVISION,
            "topic": workflow.topic,
            "audience": workflow.audience,
            "sources": [source.model_dump(mode="json") for source in workflow.sources],
            "claims": [claim.model_dump(mode="json") for claim in workflow.claims],
            "revision_count": workflow.revision_count,
            "upstream": {
                key: workflow.artifacts[key]
                for key in ("research", "evidence")
                if key in workflow.artifacts and key != self.stage.value
            },
        }
        owner = type(self.agent).__name__
        cached = self.store.lookup(self.stage.value, owner, inputs)
        if cached is not None:
            return self.output_type.model_validate_json(cached.result)
        result = self.output_type.model_validate(self.agent.run(workflow))
        self.store.complete(self.stage.value, owner, inputs, result.model_dump_json())
        return result


class OfflineStudio:
    """Opt-in draft workflow; no production, export or publication entry points."""

    def __init__(self, store: DurableHandoffs) -> None:
        self._orchestrator = Orchestrator(
            agents=[
                CachedDraftAgent(ResearchAgent(), ResearchOutput, store),
                CachedDraftAgent(EvidenceAgent(), EvidenceOutput, store),
                CachedDraftAgent(ContentAgent(), ContentDraft, store),
                SafetyAgent(),
            ]
        )

    def advance(self, workflow: Workflow) -> Workflow:
        if workflow.stage not in {
            WorkflowStage.RESEARCH,
            WorkflowStage.EVIDENCE,
            WorkflowStage.CONTENT,
            WorkflowStage.SAFETY,
        }:
            raise InvalidTransitionError("Offline Studio stops before production")
        return self._orchestrator.advance(workflow)
