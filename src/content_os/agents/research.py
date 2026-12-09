"""Research intake agent; live retrieval is intentionally not connected."""

from content_os.agents.base import BaseAgent
from content_os.agents.discovery import DiscoveryRegistry
from content_os.models.evidence import ResearchOutput
from content_os.models.workflow import Workflow, WorkflowStage


class ResearchAgent(BaseAgent):
    stage = WorkflowStage.RESEARCH

    def __init__(self, *, discovery_enabled: bool = False) -> None:
        self.discovery = DiscoveryRegistry(enabled=discovery_enabled)

    def run(self, workflow: Workflow) -> ResearchOutput:
        return ResearchOutput(
            topic=workflow.topic, sources=workflow.sources, claims=workflow.claims
        )
