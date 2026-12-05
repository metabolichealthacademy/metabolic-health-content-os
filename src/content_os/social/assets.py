"""Local operator-only asset vault; never exposes media over HTTP."""

import os
import re
import stat
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from content_os.persistence.tables import SocialAssetRow, utc_now
from content_os.social.approvals import ApprovalCenter
from content_os.social.v2 import Asset

KINDS = frozenset({"portrait", "audio", "video", "subtitle", "illustration", "document"})
MAX_BYTES = 500 * 1024 * 1024


class AssetVault:
    def __init__(self, engine: Engine, root: Path) -> None:
        self.engine = engine
        self.root = root.resolve()
        if any((parent / ".git").exists() for parent in (self.root, *self.root.parents)):
            raise ValueError("Vault must be outside Git repositories")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.root.stat().st_mode & 0o077:
            raise PermissionError("Vault directory must be private (0700)")

    def _path(self, digest: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid digest")
        return self.root / digest

    def ingest(self, asset_id: str, source: Path, kind: str, license_note: str) -> Asset:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", asset_id) or kind not in KINDS:
            raise ValueError("Invalid asset identity or kind")
        if not license_note.strip() or len(license_note) > 2000:
            raise ValueError("License note required")
        digest = sha256()
        size = 0
        temp = None
        try:
            with source.open("rb") as incoming:
                if not stat.S_ISREG(os.fstat(incoming.fileno()).st_mode):
                    raise ValueError("Regular source file required")
                with NamedTemporaryFile(dir=self.root, delete=False) as output:
                    temp = Path(output.name)
                    while chunk := incoming.read(1024 * 1024):
                        size += len(chunk)
                        if size > MAX_BYTES:
                            raise ValueError("Asset too large")
                        digest.update(chunk)
                        output.write(chunk)
            if not size:
                raise ValueError("Empty asset")
            asset = Asset(asset_id, digest.hexdigest(), license_note)
            target = self._path(asset.digest)
            with Session(self.engine) as session, session.begin():
                ApprovalCenter._serialize(session)
                row = session.get(SocialAssetRow, (asset_id, asset.digest))
                if row is not None and (
                    row.kind != kind or row.license_note != license_note or row.size_bytes != size
                ):
                    raise ValueError("Conflicting asset metadata")
                if not target.exists():
                    os.link(temp, target)
                self._verify(target, asset.digest, size)
                if row is None:
                    session.add(SocialAssetRow(
                        asset_id=asset_id, digest=asset.digest, kind=kind,
                        license_note=license_note, size_bytes=size, created_at=utc_now(),
                    ))
            return asset
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    @staticmethod
    def _verify(path: Path, digest: str, size: int) -> None:
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
            raise PermissionError("Private asset unavailable")
        with path.open("rb") as stream:
            actual = sha256()
            count = 0
            while chunk := stream.read(1024 * 1024):
                count += len(chunk)
                if count > size:
                    raise PermissionError("Asset size changed")
                actual.update(chunk)
        if count != size or actual.hexdigest() != digest:
            raise PermissionError("Asset integrity check failed")

    def resolve(self, asset: Asset) -> Path:
        """Verify registered metadata and bytes before returning a local path."""
        with Session(self.engine) as session:
            row = session.get(SocialAssetRow, (asset.asset_id, asset.digest))
            if row is None or row.license_note != asset.license_note:
                raise PermissionError("Asset not registered")
            target = self._path(asset.digest)
            self._verify(target, asset.digest, row.size_bytes)
            return target
