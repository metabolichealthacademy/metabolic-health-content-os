import json
import subprocess
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from test_media_studio import TOKEN, setup  # noqa: F401

from content_os.campaign_draft import prepare_campaign
from content_os.main import app
from content_os.media import MediaStudio
from content_os.models.workflow import WorkflowCreate
from content_os.multiscene import subtitles, validate_plan
from content_os.social.v2 import Asset


def test_multiscene_masld_fixture(setup, tmp_path):  # noqa: F811
    vault, service, request, _ = setup
    assets = tuple(Asset(**entry) for entry in request["package"]["assets"])
    claims = [
        "Synthetic MASLD scene one; not for publication.",
        "Synthetic MASLD scene two; not for publication.",
    ]
    intake = WorkflowCreate(
        topic="MASLD Short 06 synthetic acceptance test",
        sources=[{
            "id": "fixture", "title": "Synthetic fixture", "publisher": "Test",
            "url": "https://example.invalid/fixture",
        }],
        claims=[{"text": claim, "source_ids": ["fixture"]} for claim in claims],
    )
    plan = {
        "scenes": [
            {"image": "image", "seconds": 1, "caption": claim} for claim in claims
        ],
        "audio": "audio", "asset_digests": {a.asset_id: a.digest for a in assets},
    }
    draft = prepare_campaign(
        service, TOKEN, "campaign", "rev2", intake, plan, assets,
        ["youtube", "instagram", "facebook", "tiktok"],
        expected_previous="rev1", dustin=False,
        narration=request["brief"]["narration"],
    )
    assert draft["requires_human_review"] and len(draft["packages"]) == 4
    brief, package = draft["brief"], draft["packages"][0]
    studio = MediaStudio(vault)
    with pytest.raises(PermissionError):
        studio.render(TOKEN, "rev2", brief, package, "fake")
    script = service.center.approve_script(TOKEN, "rev2", brief)
    result = studio.render(TOKEN, "rev2", brief, package, script)
    identifier = result["render_id"]
    manifest, video = studio.review(TOKEN, identifier)
    assert manifest["subtitles"] == subtitles(plan["scenes"])
    assert "00:00:01,000 --> 00:00:02,000" in manifest["subtitles"]
    path = tmp_path / "multi.mp4"
    path.write_bytes(video)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True, capture_output=True, timeout=20,
    )
    info = json.loads(probe.stdout)
    assert 1.9 <= float(info["format"]["duration"]) <= 2.2
    assert any(s.get("width") == 1080 and s.get("height") == 1920 for s in info["streams"])
    with pytest.raises(PermissionError):
        studio.download_campaign(TOKEN, identifier, "fake")
    approved = studio.approve(TOKEN, identifier, manifest["asset"]["digest"])
    client = TestClient(app)
    url = f"/api/v1/studio/renders/{identifier}/campaign?approval_id={approved}"
    headers = {"Authorization": f"Bearer {TOKEN}"}
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"Authorization": "Bearer invalid"}).status_code == 401
    response = client.get(url, headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    data = studio.download_campaign(TOKEN, identifier, approved)
    assert response.content == data
    assert data == studio.download_campaign(TOKEN, identifier, approved)
    with ZipFile(BytesIO(data)) as archive:
        assert archive.read("master.mp4") == video
        assert archive.read("subtitles.srt").decode() == manifest["subtitles"]
        assert len([name for name in archive.namelist() if name.endswith("/metadata.json")]) == 4
        assert json.loads(archive.read("manifest.json")) == manifest
        for destination in ("youtube", "instagram", "facebook", "tiktok"):
            assert json.loads(archive.read(f"{destination}/metadata.json")) == (
                manifest["platform_metadata"][destination]
            )
        assert json.loads(archive.read("references.json"))["claim_map"] == brief["claim_map"]
    service.center.revoke(TOKEN, approved, "test revocation")
    assert client.get(url, headers=headers).status_code == 403
    with pytest.raises(PermissionError):
        studio.download_campaign(TOKEN, identifier, approved)


def test_plan_rejects_changed_asset_digest():
    plan = {
        "scenes": [{"image": "image", "seconds": 1, "caption": "Fixture"}],
        "audio": "audio", "asset_digests": {"image": "old", "audio": "a"},
    }
    with pytest.raises(PermissionError):
        validate_plan(plan, {"image": {"digest": "new"}, "audio": {"digest": "a"}})
