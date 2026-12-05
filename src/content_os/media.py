"""Offline media MVP; private local assets only, no release adapter."""

import shutil
import subprocess
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy.orm import Session

from content_os.multiscene import (
    campaign_zip,
    platform_metadata,
    render_scenes,
    subtitles,
    validate_plan,
)
from content_os.persistence.tables import SocialAssetRow, StudioRenderRow, utc_now
from content_os.social.approvals import ApprovalCenter
from content_os.social.assets import AssetVault
from content_os.social.v2 import Asset
from content_os.studio import fingerprint

MAX_INPUT = 32 * 1024 * 1024

VIDEO_FORMATS = {"short", "reel", "video", "video_post"}
MAX_OUTPUT = 64 * 1024 * 1024


class MediaStudio:
    def __init__(self, vault: AssetVault) -> None:
        self.vault = vault
        self.center = ApprovalCenter(vault.engine)

    def _gate(self, session, token, revision, brief, package, script_id):
        reviewer = self.center._authorized(session, token)
        self.center._current(session, revision, brief, package)
        self.center._active(session, script_id, revision, "script", brief)
        return reviewer

    def _copy_asset(self, entry: dict, kind: str, target: Path) -> None:
        asset = Asset(**entry)
        path = self.vault.resolve(asset)
        with Session(self.vault.engine) as session:
            row = session.get(SocialAssetRow, (asset.asset_id, asset.digest))
            if row is None or row.kind != kind or row.size_bytes > MAX_INPUT:
                raise ValueError("Incorrect media asset kind")
        with self.vault._open_regular(path) as incoming:
            with target.open("wb") as outgoing:
                shutil.copyfileobj(incoming, outgoing, length=1024 * 1024)
        if target.stat().st_size > MAX_INPUT:
            raise ValueError("Input exceeds render size limit")
        if sha256(target.read_bytes()).hexdigest() != asset.digest:
            raise PermissionError("Input changed")

    def _narration_gate(self, brief, package) -> None:
        """Require reviewed provenance; synthetic fixtures are never production narration."""
        plan = brief.get("media_plan", {})
        entries = [a for a in package.get("assets", []) if a["asset_id"] == plan.get("audio")]
        if len(entries) != 1:
            raise PermissionError("Registered narration required")
        entry = entries[0]
        narration = brief.get("narration")
        if not isinstance(narration, dict):
            raise PermissionError("Reviewed narration provenance required")
        if set(narration) != {"provider", "digest", "quality_reviewed", "purpose"}:
            raise PermissionError("Exact narration provenance required")
        if narration["digest"] != entry["digest"]:
            raise PermissionError("Narration digest mismatch")
        if narration["purpose"] != "production" or narration["quality_reviewed"] is not True:
            raise PermissionError("Production narration must pass human quality review")
        if narration["provider"] not in {"elevenlabs", "fish_audio", "human_recording"}:
            raise PermissionError("Robotic fallback narration prohibited")

    def render(self, token, revision, brief, package, script_id) -> dict:
        if package.get("format") not in VIDEO_FORMATS:
            raise ValueError("Video package required")
        self._narration_gate(brief, package)
        plan = brief.get("media_plan", {})
        if "scenes" in plan:
            return self._render_multi(token, revision, brief, package, script_id)
        if set(plan) != {"image", "audio", "duration_seconds"}:
            raise ValueError("Reviewed media plan required")
        duration = plan["duration_seconds"]
        if type(duration) is not int or not 1 <= duration <= 60:
            raise ValueError("Duration must be 1–60 seconds")
        entries = {entry["asset_id"]: entry for entry in package["assets"]}
        if plan["image"] not in entries or plan["audio"] not in entries:
            raise ValueError("Media plan assets not registered in package")
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            self._gate(session, token, revision, brief, package, script_id)
        self.vault._check_root()
        with TemporaryDirectory(dir=self.vault.root) as directory:
            work = Path(directory)
            self._copy_asset(entries[plan["image"]], "illustration", work / "image.png")
            self._copy_asset(entries[plan["audio"]], "audio", work / "audio.wav")
            output = work / "video.mp4"
            # Fixed input formats and local-only protocols prevent playlist/network inputs.
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-y",
                "-protocol_whitelist", "file", "-f", "image2", "-c:v", "png",
                "-loop", "1", "-framerate", "30", "-pattern_type", "none",
                "-i", str(work / "image.png"),
                "-protocol_whitelist", "file", "-f", "wav", "-i", str(work / "audio.wav"),
                "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,"
                "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1",
                "-af", "apad", "-t", str(duration), "-c:v", "libx264",
                "-pix_fmt", "yuv420p", "-threads", "2", "-preset", "fast",
                "-b:v", "2M", "-maxrate", "3M", "-bufsize", "6M", "-fs", str(MAX_OUTPUT),
                "-c:a", "aac", "-movflags", "+faststart", str(output),
            ], check=True, timeout=180, capture_output=True)
            if not 0 < output.stat().st_size <= MAX_OUTPUT:
                raise ValueError("Invalid rendered media size")
            asset = self.vault.ingest(
                "render-" + fingerprint([revision, package, script_id])[:48],
                output, "video", "Derived from operator-authorized reviewed assets",
            )
        manifest = {
            "revision": revision, "brief": brief, "package": package,
            "script_id": script_id, "asset": asdict(asset),
            "renderer": "ffmpeg-local-v1", "publish_enabled": False,
        }
        identifier = fingerprint(manifest)
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            self._gate(session, token, revision, brief, package, script_id)
            if session.get(StudioRenderRow, identifier) is None:
                session.add(StudioRenderRow(
                    id=identifier, revision=revision, manifest=manifest, created_at=utc_now(),
                ))
        return {"render_id": identifier, "manifest": manifest}

    def _render_multi(self, token, revision, brief, package, script_id):
        plan = brief["media_plan"]
        entries = {entry["asset_id"]: entry for entry in package["assets"]}
        duration = validate_plan(plan, entries)
        metadata = platform_metadata(brief)
        destination = package["destination"]
        if destination not in metadata or any(
            package[key] != metadata[destination][key] for key in ("title", "caption", "cta")
        ):
            raise PermissionError("Package metadata differs from approved brief")
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            self._gate(session, token, revision, brief, package, script_id)
        self.vault._check_root()
        with TemporaryDirectory(dir=self.vault.root) as directory:
            work = Path(directory)
            self._copy_asset(entries[plan["audio"]], "audio", work / "audio.wav")
            for index, scene in enumerate(plan["scenes"]):
                self._copy_asset(
                    entries[scene["image"]], "illustration", work / f"image-{index}.png",
                )
            render_scenes(work, plan["scenes"], duration, brief["dustin"])
            output = work / "video.mp4"
            if not 0 < output.stat().st_size <= MAX_OUTPUT:
                raise ValueError("Invalid rendered media size")
            asset = self.vault.ingest(
                "render-" + fingerprint([revision, package, script_id])[:48],
                output, "video", "Derived from registered reviewed assets",
            )
        manifest = {
            "revision": revision, "brief": brief, "package": package,
            "script_id": script_id, "asset": asdict(asset),
            "renderer": "ffmpeg-multiscene-v1", "publish_enabled": False,
            "paid_api_enabled": False, "subtitles": subtitles(plan["scenes"]),
            "platform_metadata": metadata,
        }
        identifier = fingerprint(manifest)
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            self._gate(session, token, revision, brief, package, script_id)
            existing = session.get(StudioRenderRow, identifier)
            if existing is None:
                session.add(StudioRenderRow(
                    id=identifier, revision=revision, manifest=manifest, created_at=utc_now(),
                ))
            elif existing.manifest != manifest:
                raise PermissionError("Stored render integrity mismatch")
        return {"render_id": identifier, "manifest": manifest}

    def download_campaign(self, token: str, identifier: str, approval_id: str) -> bytes:
        manifest, _ = self.review(token, identifier)
        if manifest["renderer"] != "ffmpeg-multiscene-v1":
            raise ValueError("Multi-scene render required")
        video = self.download(token, identifier, approval_id)
        result = campaign_zip(manifest, video)
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            current, _ = self._load(session, token, identifier)
            approval = self.center._active(
                session, approval_id, current["revision"], "media", current,
            )
            if approval.parent_id != current["script_id"]:
                raise PermissionError("Media approval parent mismatch")
        return result

    def _load(self, session, token, identifier):
        row = session.get(StudioRenderRow, identifier)
        if row is None or fingerprint(row.manifest) != identifier:
            raise PermissionError("Render unavailable")
        manifest = row.manifest
        if manifest["revision"] != row.revision:
            raise PermissionError("Render revision mismatch")
        self._narration_gate(manifest["brief"], manifest["package"])
        reviewer = self._gate(
            session, token, row.revision, manifest["brief"],
            manifest["package"], manifest["script_id"],
        )
        return manifest, reviewer

    def _bytes(self, manifest: dict) -> bytes:
        asset = Asset(**manifest["asset"])
        path = self.vault.resolve(asset)
        with self.vault._open_regular(path) as incoming:
            data = incoming.read(MAX_OUTPUT + 1)
        if len(data) > MAX_OUTPUT or sha256(data).hexdigest() != asset.digest:
            raise PermissionError("Rendered bytes changed")
        return data

    def review(self, token: str, identifier: str) -> tuple[dict, bytes]:
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            manifest, _ = self._load(session, token, identifier)
        data = self._bytes(manifest)
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            self._load(session, token, identifier)
        return manifest, data

    def approve(self, token: str, identifier: str, reviewed_digest: str) -> str:
        manifest, _ = self.review(token, identifier)
        if reviewed_digest != manifest["asset"]["digest"]:
            raise PermissionError("Exact reviewed digest required")
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            manifest, reviewer = self._load(session, token, identifier)
            return self.center._record(
                session, reviewer, manifest["revision"], "media",
                manifest, manifest["script_id"],
            )

    def download(self, token: str, identifier: str, approval_id: str) -> bytes:
        manifest, data = self.review(token, identifier)
        with Session(self.vault.engine) as session, session.begin():
            self.center._serialize(session)
            manifest, _ = self._load(session, token, identifier)
            approval = self.center._active(
                session, approval_id, manifest["revision"], "media", manifest,
            )
            if approval.parent_id != manifest["script_id"]:
                raise PermissionError("Media approval parent mismatch")
        return data

