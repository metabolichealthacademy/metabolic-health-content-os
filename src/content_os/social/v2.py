"""Offline social content packages; never an external release adapter."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from content_os.studio import ReviewReceipt, check_brief_review, check_review, fingerprint

DESTINATIONS = {
    "youtube": ("youtube", "https://youtube.com/@themetabolichealthacademy"),
    "instagram": ("instagram", "https://instagram.com/themetabolichealthacademy"),
    "instagram_secondary": ("instagram", "https://instagram.com/metabolichealthmd"),
    "facebook": ("facebook", "https://www.facebook.com/profile.php?id=61594829624891"),
    "tiktok": ("tiktok", "https://www.tiktok.com/@metabolichealthacademy"),
    "x": ("x", "https://x.com/themhacademy"),
    "threads": ("threads", "https://www.threads.com/@metabolichealthmd"),
    "reddit_profile": ("reddit", "https://www.reddit.com/user/MetabolicNews/"),
    "reddit_community": ("reddit", "https://www.reddit.com/r/MetabolicHealthNews/"),
    "substack": ("substack", "https://open.substack.com/pub/themetabolichealthacademy"),
    "website": ("website", "https://themetabolichealthacademy.com/"),
}
# Public links are user-supplied; not authenticated platform account IDs.
AGENTS = {
    "youtube": ("short", "Searchable title, description, subscribe CTA"),
    "instagram": ("reel", "Hook, caption, save/share CTA"),
    "facebook": ("reel", "Plain-language context and sharing CTA"),
    "tiktok": ("video", "Short hook, caption, AI disclosure"),
    "x": ("video_post", "Concise evidence summary and source"),
    "threads": ("conversation", "Educational question and discussion"),
    "reddit": ("article", "Evidence, limitations and community rules"),
    "substack": ("newsletter", "Expanded explanation and references"),
    "website": ("article", "Evergreen explanation and references"),
}
INSTAGRAM_MODULES = (
    "REEL", "VIRAL", "CAPTION", "CAROUSEL", "STORY", "PROFILE", "PLAN",
    "HUMAN", "COMMENT", "REPLY", "DM", "REPURPOSE", "AUDIT",
)
TEMPLATE = {
    "revision": "MHA-MASLD-R01-v0.4",
    "presenter": "Dustin Beck — fictional AI educational presenter, not a physician",
    "avatar_model": "Creatify Aurora V2",
    "voice": "Authorized Dustin Beck narration",
    "width": 1080,
    "height": 1920,
    "fps": 30,
    "video_codec": "h264",
    "audio_codec": "aac",
    "subtitles": "embedded and SRT",
    "opening": "approved topic-specific talking avatar",
    "body": "medical illustrations",
    "closing": "disclosure and CTA",
    "paid_generation_enabled": False,
}


@dataclass(frozen=True)
class Asset:
    asset_id: str
    digest: str
    license_note: str

    def __post_init__(self) -> None:
        if not self.asset_id.strip() or not self.license_note.strip():
            raise ValueError("Asset identity and license required")
        if len(self.digest) != 64 or any(c not in "0123456789abcdef" for c in self.digest):
            raise ValueError("Invalid asset digest")

    @classmethod
    def from_local(cls, asset_id: str, path: Path, license_note: str) -> "Asset":
        return cls(asset_id, sha256(path.read_bytes()).hexdigest(), license_note)


def draft_package(
    destination: str, brief: dict, assets: tuple[Asset, ...], *,
    title: str, caption: str, cta: str,
) -> dict:
    """Build a draft from supplied text; no autonomous content verification."""
    if destination not in DESTINATIONS:
        raise ValueError("Unknown destination")
    if not assets or len({asset.asset_id for asset in assets}) != len(assets):
        raise ValueError("Unique asset references required")
    if not all(isinstance(s, str) and s.strip() for s in (title, caption, cta)):
        raise ValueError("Title, caption and CTA required")
    platform, url = DESTINATIONS[destination]
    fmt, instruction = AGENTS[platform]
    return {
        "destination": destination,
        "destination_url": url,
        "platform": platform,
        "format": fmt,
        "agent_instruction": instruction,
        "brief_hash": fingerprint(brief),
        "assets": [asdict(asset) for asset in assets],
        "title": title,
        "caption": caption,
        "cta": cta,
        **({"template": dict(TEMPLATE)} if fmt in {"short", "reel", "video", "video_post"} else {}),
        "status": "draft",
        "publish_enabled": False,
        "paid_api_enabled": False,
    }


def review_preview(
    package: dict, brief: dict, script_receipt: ReviewReceipt | None,
    package_receipt: ReviewReceipt | None,
) -> dict:
    """Validate exact snapshot receipts, not reviewer identity or release authority."""
    check_brief_review(brief, script_receipt)
    if package.get("brief_hash") != fingerprint(brief):
        raise PermissionError("Brief changed")
    check_review("export", package, package_receipt)
    try:
        assets = tuple(Asset(**asset) for asset in package["assets"])
        expected = draft_package(
            package["destination"], brief, assets,
            title=package["title"], caption=package["caption"], cta=package["cta"],
        )
        if fingerprint(package) != fingerprint(expected):
            raise ValueError("Package differs from registered draft structure")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise PermissionError("Invalid offline package") from exc
    return {
        "fingerprint": fingerprint(package),
        "status": "review_preview_only",
        "publish_enabled": False,
        "paid_api_enabled": False,
    }


def publish(*args: object, **kwargs: object) -> None:
    raise PermissionError("Publishing disabled; no external adapter")


def analytics_snapshot(destination: str, period: str, metrics: dict[str, int]) -> dict:
    """Manual aggregate inputs; no fabricated metrics or personal records."""
    allowed = {"views", "reach", "likes", "comments", "shares", "saves", "subscribers"}
    if destination not in DESTINATIONS or not period.strip() or not metrics:
        raise ValueError("Destination, period and metrics required")
    if any(k not in allowed or type(v) is not int or v < 0 for k, v in metrics.items()):
        raise ValueError("Invalid aggregate metric")
    return {
        "destination": destination,
        "period": period,
        "source": "manual_unverified",
        "metrics": dict(metrics),
    }
