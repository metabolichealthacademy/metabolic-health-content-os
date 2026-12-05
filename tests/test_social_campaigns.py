import json
import os
from hashlib import sha256

import pytest

from content_os.persistence.database import build_engine, initialize_database
from content_os.social.assets import AssetVault
from content_os.social.campaigns import CampaignService, DestinationDraft
from content_os.social.v2 import DESTINATIONS, Asset, publish
from content_os.studio import production_brief

TOKEN = "a" * 48


@pytest.fixture
def campaign(tmp_path, monkeypatch):
    engine = build_engine(f"sqlite:///{tmp_path / 'campaign.db'}")
    initialize_database(engine)
    monkeypatch.setenv("MHA_REVIEWER_DIGESTS", json.dumps({
        "reviewer": sha256(TOKEN.encode()).hexdigest(),
    }))
    vault = AssetVault(engine, tmp_path / "vault")
    source = tmp_path / "fixture.bin"
    source.write_bytes(b"synthetic media fixture")
    asset = vault.ingest("master", source, "video", "test license")
    brief = production_brief("Topic", ["short"], ["source"], dustin=True)
    brief.update(
        script="script", storyboard="storyboard", asset_licenses="authorized",
        safety_review="reviewed", claim_map={"claim": ["source"]},
    )
    yield vault, source, asset, brief
    engine.dispose()


def test_vault_versions_and_integrity(campaign):
    vault, source, asset, _ = campaign
    assert vault.ingest("master", source, "video", "test license") == asset
    with pytest.raises(ValueError):
        vault.ingest("master", source, "audio", "test license")
    for identity, kind, note in (
        ("../bad", "video", "license"),
        ("valid", "unknown", "license"),
        ("valid", "video", ""),
    ):
        with pytest.raises(ValueError):
            vault.ingest(identity, source, kind, note)
    with pytest.raises(PermissionError):
        vault.resolve(Asset("unknown", asset.digest, asset.license_note))
    with pytest.raises(PermissionError):
        vault.resolve(Asset(asset.asset_id, asset.digest, "changed license"))
    source.write_bytes(b"new version")
    new = vault.ingest("master", source, "video", "test license")
    assert new.digest != asset.digest
    assert vault.resolve(asset).read_bytes() == b"synthetic media fixture"
    path = vault.resolve(new)
    path.write_bytes(b"tampered")
    with pytest.raises(PermissionError):
        vault.resolve(new)
    path.unlink()
    with pytest.raises(PermissionError):
        vault.resolve(new)


def test_campaign_all_destinations_and_review(campaign):
    vault, _, asset, brief = campaign
    service = CampaignService(vault)
    drafts = tuple(
        DestinationDraft(key, f"Title {key}", f"Caption {key}", "Learn", (asset,))
        for key in DESTINATIONS
    )
    packages = service.prepare("campaign", "rev1", brief, drafts, expected_previous=None)
    assert {p["destination"] for p in packages} == set(DESTINATIONS)
    assert all(not p["publish_enabled"] and not p["paid_api_enabled"] for p in packages)
    package = packages[0]
    with pytest.raises(PermissionError):
        service.preview(TOKEN, "rev1", brief, package, "fake")
    script = service.center.approve_script(TOKEN, "rev1", brief)
    approval = service.center.approve_package(TOKEN, "rev1", brief, package, script)
    with pytest.raises(PermissionError):
        service.preview("invalid", "rev1", brief, package, approval)
    assert not service.center.preview(TOKEN, "rev1", brief, package, approval)[
        "asset_bytes_verified"
    ]
    preview = service.preview(TOKEN, "rev1", brief, package, approval)
    assert preview["asset_bytes_verified"] and not preview["publish_enabled"]
    with pytest.raises(PermissionError):
        service.preview(TOKEN, "rev1", brief, packages[1], approval)
    service.center.revoke(TOKEN, script, "withdrawn")
    with pytest.raises(PermissionError):
        service.preview(TOKEN, "rev1", brief, package, approval)
    with pytest.raises(PermissionError):
        publish(package, approval)


def test_campaign_rejects_invalid_assets_and_stale_revision(campaign):
    vault, _, asset, brief = campaign
    service = CampaignService(vault)
    draft = DestinationDraft("youtube", "Title", "Caption", "Learn", (asset,))
    for drafts in ((), (draft, draft)):
        with pytest.raises(ValueError):
            service.prepare("campaign", "rev1", brief, drafts, expected_previous=None)
    bad = DestinationDraft("youtube", "Title", "Caption", "Learn", (
        Asset("missing", asset.digest, "test license"),
    ))
    with pytest.raises(PermissionError):
        service.prepare("campaign", "rev1", brief, (bad,), expected_previous=None)
    package = service.prepare("campaign", "rev1", brief, (draft,), expected_previous=None)[0]
    script = service.center.approve_script(TOKEN, "rev1", brief)
    approval = service.center.approve_package(TOKEN, "rev1", brief, package, script)
    service.prepare("campaign", "rev2", brief, (draft,), expected_previous="rev1")
    with pytest.raises(PermissionError):
        service.preview(TOKEN, "rev1", brief, package, approval)
    script = service.center.approve_script(TOKEN, "rev2", brief)
    approval = service.center.approve_package(TOKEN, "rev2", brief, package, script)
    vault.resolve(asset).write_bytes(b"changed")
    with pytest.raises(PermissionError):
        service.preview(TOKEN, "rev2", brief, package, approval)


def test_persistent_metrics(campaign):
    vault, _, asset, brief = campaign
    service = CampaignService(vault)
    draft = DestinationDraft("youtube", "Title", "Caption", "Learn", (asset,))
    service.prepare("campaign", "rev1", brief, (draft,), expected_previous=None)
    first = service.record_metrics(TOKEN, "rev1", "youtube", "week1", {"views": 10})
    service.record_metrics(TOKEN, "rev1", "youtube", "week1", {"views": 15})
    history = CampaignService(vault).metrics_history(TOKEN, "rev1")
    assert len(history) == 2
    assert history[0]["id"] == first
    assert all(row["reviewer"] == "reviewer" for row in history)
    assert all(row["source"] == "manual_unverified" for row in history)
    for revision, destination, period, metrics in (
        ("unknown", "youtube", "week1", {"views": 1}),
        ("rev1", "unknown", "week1", {"views": 1}),
        ("rev1", "instagram", "week1", {"views": 1}),
        ("rev1", "youtube", "x" * 101, {"views": 1}),
        ("rev1", "youtube", "week1", {"views": -1}),
    ):
        with pytest.raises(ValueError):
            service.record_metrics(TOKEN, revision, destination, period, metrics)
    with pytest.raises(PermissionError):
        service.metrics_history("invalid", "rev1")
    service.center.retire_reviewer("reviewer", "retired")
    with pytest.raises(PermissionError):
        service.record_metrics(TOKEN, "rev1", "youtube", "week2", {"views": 1})


def test_vault_rejects_symlinks_special_files_and_public_permissions(campaign, tmp_path):
    vault, source, asset, _ = campaign
    link = tmp_path / "link"
    link.symlink_to(source)
    with pytest.raises(PermissionError):
        vault.ingest("link", link, "video", "test")
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    with pytest.raises(PermissionError):
        vault.ingest("fifo", fifo, "video", "test")
    root_link = tmp_path / "vault-link"
    root_link.symlink_to(vault.root, target_is_directory=True)
    with pytest.raises(PermissionError):
        AssetVault(vault.engine, root_link)
    path = vault.resolve(asset)
    path.chmod(0o644)
    with pytest.raises(PermissionError):
        vault.resolve(asset)
    path.unlink()
    path.symlink_to(source)
    with pytest.raises(PermissionError):
        vault.resolve(asset)


def test_vault_root_replacement_and_size_limits(campaign, tmp_path, monkeypatch):
    vault, source, asset, _ = campaign
    monkeypatch.setattr("content_os.social.assets.MAX_BYTES", 1)
    with pytest.raises(ValueError):
        vault.ingest("large", source, "video", "test")
    source.write_bytes(b"")
    with pytest.raises(ValueError):
        vault.ingest("empty", source, "video", "test")
    vault.root.chmod(0o755)
    with pytest.raises(PermissionError):
        vault.resolve(asset)
    vault.root.chmod(0o700)
    vault.root.rename(tmp_path / "old-vault")
    vault.root.mkdir(mode=0o700)
    with pytest.raises(PermissionError):
        vault.resolve(asset)
