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
        if task not in {"research", "evidence", "content", "visual", "safety"}:
            raise PermissionError("Only draft-stage handoffs are supported")
        if not owner.strip():
            raise ValueError("Owner required")
        return self._record(task, owner, fingerprint(inputs), result)

    def _record(self, task: str, owner: str, input_hash: str, result: str) -> Handoff:
        if task not in {"research", "evidence", "content", "visual", "safety"}:
            raise PermissionError("Only draft-stage handoffs are supported")
        key = (task, owner, input_hash)
        entry = Handoff(task, owner, key[2], result)
        if key in self._results and self._results[key] != entry:
            raise ValueError("Conflicting handoff; use a new input revision")
        self._results[key] = entry
        return entry

    def lookup(self, task: str, owner: str, inputs: object) -> Handoff | None:
        return self._results.get((task, owner, fingerprint(inputs)))


def video_editorial_guidance(formats: list[str]) -> dict[str, list[str]]:
    """Return advisory, format-specific instructions; never approve a video."""
    normalized = {fmt.strip().lower().replace("-", "_").replace(" ", "_") for fmt in formats}
    guidance: dict[str, list[str]] = {}
    if normalized & {"long", "long_form", "long_video", "youtube_long", "youtube_long_form"}:
        guidance["long"] = [
            "Hook in the first five seconds; first useful point by about 15–30 seconds.",
            "Deliver the promised points, then the practical summary; no optional late tangents.",
            "Plan visual resets every 30–60 seconds and narrative re-hooks every 75–105 seconds.",
            "Resolve each re-hook promptly using verified claims and necessary qualifications.",
            "Recommend one available related video before sign-off; verify end-screen placement.",
            "Preserve required disclosures, medical qualifications and exact-revision review.",
        ]
    if normalized & {"short", "shorts", "short_video", "youtube_short", "youtube_shorts",
                     "reel", "reels", "tiktok", "vertical_video"}:
        guidance["short"] = [
            "Start with a source-supported statement or contextualized number in 1–2 seconds.",
            "Show the key takeaway immediately; skip generic greetings, date and logo intros.",
            "One focused claim with necessary qualifications; re-engage naturally if helpful.",
            "For YouTube Shorts, plan one available related video or a truthful alternative.",
            "Preserve required disclosures, medical qualifications and exact-revision review.",
        ]
    return guidance


def production_brief(
    topic: str, formats: list[str], source_ids: list[str], *, dustin: bool
) -> dict:
    """Create a draft brief, not a medically verified script."""
    if not isinstance(topic, str) or not topic.strip() or not formats or not source_ids:
        raise ValueError("Topic, formats and evidence references required")
    if any(not isinstance(fmt, str) or not fmt.strip() for fmt in formats):
        raise ValueError("Formats must be nonblank strings")
    if any(not isinstance(ref, str) or not ref.strip() for ref in source_ids):
        raise ValueError("Evidence references must be nonblank strings")
    brief: dict = {
        "topic": topic,
        "dustin": dustin,
        "formats": sorted(set(formats)),
        "source_ids": sorted(set(source_ids)),
        "spoken_disclaimer": SPOKEN if dustin else "",
        "written_disclaimer": WRITTEN,
        "status": "draft",
        "required": ["claim_map", "script", "storyboard", "asset_licenses", "safety_review"],
    }
    guidance = video_editorial_guidance(formats)
    if guidance:
        brief["video_editorial_guidance"] = guidance
    return brief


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


def validate_reviewable_brief(brief: dict) -> None:
    """Structural validation only; evidence and clinical review are separate."""
    for field in ("topic", "script", "storyboard", "asset_licenses", "safety_review"):
        value = brief.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Missing or invalid {field}")
    for field in ("formats", "source_ids"):
        values = brief.get(field)
        if not isinstance(values, list) or not values or any(
            not isinstance(value, str) or not value.strip() for value in values
        ):
            raise ValueError(f"Missing or invalid {field}")
    written = brief.get("written_disclaimer")
    if not isinstance(written, str) or WRITTEN not in written:
        raise ValueError("Required written disclaimer missing")
    if type(brief.get("dustin")) is not bool:
        raise ValueError("Presenter flag required")
    spoken = brief.get("spoken_disclaimer")
    if brief["dustin"] and (not isinstance(spoken, str) or SPOKEN not in spoken):
        raise ValueError("Required spoken disclaimer missing")
    claims = brief.get("claim_map")
    if not isinstance(claims, dict) or not claims:
        raise ValueError("Claim map required")
    for claim, refs in claims.items():
        if (
            not isinstance(claim, str)
            or not claim.strip()
            or not isinstance(refs, list)
            or not refs
            or any(not isinstance(ref, str) or ref not in brief["source_ids"] for ref in refs)
        ):
            raise ValueError("Every mapped claim needs a listed source")


def check_brief_review(brief: dict, receipt: ReviewReceipt | None) -> None:
    """Check completeness and exact revision, without granting authorization."""
    validate_reviewable_brief(brief)
    check_review("script", brief, receipt)


def queue_production_brief(
    brain: SharedBrain, brief: dict, receipt: ReviewReceipt | None
) -> Handoff:
    """Fail closed: this offline module cannot authenticate a reviewer."""
    raise PermissionError("Production disabled pending authenticated approval integration")
