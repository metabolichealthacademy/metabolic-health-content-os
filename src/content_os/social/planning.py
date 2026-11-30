"""Build a deterministic, offline preview of a planned release."""

from dataclasses import dataclass
from hashlib import sha256
import json
import re


@dataclass(frozen=True)
class ReleasePlan:
    revision: str
    account_id: str
    caption: str
    asset_sha256: tuple[str, ...]
    platform: str = "instagram"

    def __post_init__(self) -> None:
        if self.platform != "instagram":
            raise ValueError("Only Instagram planning is supported")
        if not all(
            isinstance(value, str) and value.strip()
            for value in (self.revision, self.account_id, self.caption)
        ):
            raise ValueError("Revision, account and caption are required")
        if not isinstance(self.asset_sha256, tuple) or not self.asset_sha256:
            raise ValueError("Asset hashes are required as an immutable tuple")
        if any(
            not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
            for value in self.asset_sha256
        ):
            raise ValueError("Invalid asset SHA-256")

    def fingerprint(self) -> str:
        payload = {
            "revision": self.revision,
            "account_id": self.account_id,
            "caption": self.caption,
            "assets": self.asset_sha256,
            "platform": self.platform,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return sha256(canonical.encode("utf-8")).hexdigest()

    def dry_run(self) -> dict[str, str | bool]:
        return {
            "fingerprint": self.fingerprint(),
            "platform": self.platform,
            "account_id": self.account_id,
            "status": "preview_only",
            "publish_enabled": False,
        }
