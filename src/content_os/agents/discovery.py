"""Manual discovery metadata, deliberately isolated from clinical evidence."""

from dataclasses import dataclass, field
from datetime import date

TOPICS = {
    "OBM-001": ("obesity pharmacotherapy", "weight-loss medications"),
    "INC-001": ("GLP-1 receptor agonists",),
    "INC-002": ("dual GIP and GLP-1 agonists",),
    "INC-003": ("semaglutide",),
    "INC-004": ("tirzepatide",),
    "INC-005": ("liraglutide",),
    "EMG-001": ("emerging obesity drugs",),
    "CVD-001": ("obesity and hypertension",),
    "DM-001": ("obesity and type 2 diabetes", "diabesity"),
    "LIV-001": ("obesity and MASLD",),
    "LIV-002": ("obesity and MASH",),
    "CVD-002": ("cardiovascular outcomes of obesity drugs",),
    "SUR-001": ("bariatric surgery versus GLP-1 therapy",),
    "SUR-002": ("combination bariatric and GLP-1 therapy",),
    "SUR-003": ("post-surgical weight regain",),
    "RSK-001": ("metabolic risk stratification in obesity",),
    "RSK-002": ("treatment nonresponse",),
    "LIV-003": ("liver fibrosis evidence",),
    "DM-002": ("diabetes outcomes",),
}


def normalize(label: str) -> str:
    return " ".join(label.casefold().split())


ALIASES = {
    normalize(alias): topic_id
    for topic_id, labels in TOPICS.items()
    for alias in labels
}


@dataclass(frozen=True)
class DiscoveryProvenance:
    platform: str
    observed_on: date
    alias: str


@dataclass(frozen=True)
class VerificationRequest:
    topic_id: str
    topic: str
    provenance: tuple[DiscoveryProvenance, ...]
    status: str = field(default="unverified", init=False)


class DiscoveryRegistry:
    """Opt-in, process-local registry; no network or evidence promotion."""

    def __init__(self, *, enabled: bool = False) -> None:
        self._enabled = enabled is True
        self._records: dict[str, set[DiscoveryProvenance]] = {}

    def ingest(self, label: str, *, observed_on: date) -> str:
        if not self._enabled:
            raise PermissionError("Discovery intake is disabled")
        if type(observed_on) is not date:
            raise ValueError("A discovery date is required")
        if not isinstance(label, str) or len(label) > 200:
            raise ValueError("Invalid topic label")
        alias = normalize(label)
        if alias not in ALIASES:
            raise ValueError("Topic is outside the reviewed vocabulary")
        topic_id = ALIASES[alias]
        self._records.setdefault(topic_id, set()).add(
            DiscoveryProvenance("VuMedi", observed_on, alias)
        )
        return topic_id

    def verification_requests(self) -> tuple[VerificationRequest, ...]:
        """Return research requests only, never clinical sources or claims."""
        return tuple(
            VerificationRequest(
                topic_id,
                TOPICS[topic_id][0],
                tuple(sorted(records, key=lambda p: (p.observed_on, p.alias))),
            )
            for topic_id, records in sorted(self._records.items())
        )
