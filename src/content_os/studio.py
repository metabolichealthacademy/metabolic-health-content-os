"""Additive, local-only Studio foundation; not an authenticated release service."""

from dataclasses import dataclass
from hashlib import sha256
from json import dumps
from typing import Literal

SPOKEN = (
    "Dustin Beck is the fictional AI educational narrator for The Metabolic Health "
    "Academy — not a physician. Everything here is for education only, not medical "
    "advice. Always talk to your own doctor about your health decisions."
)
WRITTEN = (
    "Independent educational initiative. For education only, not medical advice. "
    "No individualized diagnosis, treatment or patient management. No patient–physician "
    "relationship. Views are the creator's own, not those of any reviewer’s employer "
    "or institution. No employer endorsement. Talk to your own doctor."
)
Gate = Literal["script", "export", "publish"]


def fingerprint(value: object) -> str:
    """Bind a decision to a canonical JSON snapshot."""
    return sha256(dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class Handoff:
    task: str
    owner: str
    input_hash: str
    result: str


class SharedBrain:
    """In-process cache of completed handoffs; never a patient-data store."""

    def __init__(self) -> None:
        self._results: dict[tuple[str, str, str], Handoff] = {}

    def complete(self, task: str, owner: str, inputs: object, result: str) -> Handoff:
        if task == "production":
            raise PermissionError("Use the reviewed production queue")
        return self._record(task, owner, fingerprint(inputs), result)

    def _record(self, task: str, owner: str, input_hash: str, result: str) -> Handoff:
        key = (task, owner, input_hash)
        entry = Handoff(task, owner, key[2], result)
        if key in self._results and self._results[key] != entry:
            raise ValueError("Conflicting handoff; use a new input revision")
        self._results[key] = entry
        return entry

    def lookup(self, task: str, owner: str, inputs: object) -> Handoff | None:
        return self._results.get((task, owner, fingerprint(inputs)))


def production_brief(
    topic: str, formats: list[str], source_ids: list[str], *, dustin: bool
) -> dict:
    """Create a draft brief, not a medically verified script."""
    if not topic.strip() or not formats or not source_ids:
        raise ValueError("Topic, formats and evidence references required")
    if any(not isinstance(ref, str) or not ref.strip() for ref in source_ids):
        raise ValueError("Evidence references must be nonblank strings")
    return {
        "topic": topic,
        "formats": sorted(set(formats)),
        "source_ids": sorted(set(source_ids)),
        "spoken_disclaimer": SPOKEN if dustin else "",
        "written_disclaimer": WRITTEN,
        "status": "draft",
        "required": ["claim_map", "script", "storyboard", "asset_licenses", "safety_review"],
    }


@dataclass(frozen=True)
class ReviewReceipt:
    gate: Gate
    snapshot_hash: str
    reviewer: str


def check_review(
    gate: Gate, snapshot: object, receipt: ReviewReceipt | None
) -> None:
    """Check exact snapshot binding only; caller must authenticate reviewer.

    This is not authorization to execute any external action.
    """
    if gate not in ("script", "export", "publish"):
        raise ValueError("Unknown gate")
    if (
        receipt is None
        or receipt.gate != gate
        or not receipt.reviewer.strip()
        or receipt.snapshot_hash != fingerprint(snapshot)
    ):
        raise PermissionError("Exact human review receipt required")


def assert_release_disabled() -> None:
    """No export or publishing adapter is available in this foundation."""
    raise PermissionError("External release disabled pending authenticated integration")


def queue_production_brief(
    brain: SharedBrain, brief: dict, receipt: ReviewReceipt | None
) -> Handoff:
    """Record an offline production handoff only after review of this entire brief."""
    check_review("script", brief, receipt)
    return brain._record("production", "producer", receipt.snapshot_hash, "queued")
