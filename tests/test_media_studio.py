import json
import struct
import subprocess
import wave
import zlib
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from content_os.api import media_studio
from content_os.main import app
from content_os.media import MediaStudio
from content_os.persistence.database import build_engine, initialize_database
from content_os.social.assets import AssetVault
from content_os.social.campaigns import CampaignService, DestinationDraft
from content_os.social.v2 import Asset
from content_os.studio import production_brief

TOKEN = "m" * 48
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
BASE = "/api/v1/studio"


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(
        ">I", zlib.crc32(kind + data),
    )


@pytest.fixture
def setup(tmp_path, monkeypatch):
    engine = build_engine(f"sqlite:///{tmp_path / 'media.db'}")
    initialize_database(engine)
    monkeypatch.setenv("MHA_REVIEWER_DIGESTS", json.dumps({
        "reviewer": sha256(TOKEN.encode()).hexdigest(),
    }))
    monkeypatch.setenv("MHA_STUDIO_VAULT", str(tmp_path / "vault"))
    monkeypatch.setattr(media_studio, "get_engine", lambda: engine)
    vault = AssetVault(engine, tmp_path / "vault")
    image = tmp_path / "fixture.png"
    image.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
        + png_chunk(b"IDAT", zlib.compress((b"\x00" + b"\x0b\x2d\x4d" * 2) * 2))
        + png_chunk(b"IEND", b"")
    )
    audio = tmp_path / "fixture.wav"
    with wave.open(str(audio), "wb") as track:
        track.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        track.writeframes(b"\x00\x00" * 16000)
    assets = (
        vault.ingest("image", image, "illustration", "Synthetic fixture"),
        vault.ingest("audio", audio, "audio", "Synthetic silence"),
    )
    brief = production_brief("MASLD Short 06 technical fixture", ["short"], ["fixture"],
                             dustin=False)
    brief.update(
        script="Synthetic fixture only; not educational content.",
        storyboard="Solid test image", asset_licenses="Synthetic test assets",
        safety_review="Test only", claim_map={"Fixture": ["fixture"]},
        media_plan={"image": "image", "audio": "audio", "duration_seconds": 1},
        narration={"provider": "human_recording", "digest": assets[1].digest,
                   "quality_reviewed": True, "purpose": "production"},
    )
    service = CampaignService(vault)
    drafts = (DestinationDraft("youtube", "Test", "Not for release", "Review", assets),)
    package = service.prepare("campaign", "rev1", brief, drafts, expected_previous=None)[0]
    script = service.center.approve_script(TOKEN, "rev1", brief)
    request = {"revision": "rev1", "brief": brief, "package": package, "script_id": script}
    yield vault, service, request, drafts
    engine.dispose()


def test_real_render_api_and_revocation(setup, tmp_path):
    vault, service, request, _ = setup
    client = TestClient(app)
    page = client.get(BASE)
    assert page.status_code == 200
    assert "width=device-width" in page.text and "Approve exact rendered bytes" in page.text
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert client.post(BASE + "/render", json=request).status_code == 401
    assert client.post(BASE + "/render", json=dict(request, script_id="fake"),
                       headers=HEADERS).status_code == 403
    response = client.post(BASE + "/render", json=request, headers=HEADERS)
    assert response.status_code == 200, response.text
    result = response.json()
    path = BASE + "/renders/" + result["render_id"]
    digest = result["manifest"]["asset"]["digest"]
    assert client.get(path + "/review").status_code == 401
    review = client.get(path + "/review", headers=HEADERS)
    assert review.status_code == 200
    assert sha256(review.content).hexdigest() == digest
    file = tmp_path / "actual.mp4"
    file.write_bytes(review.content)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(file)],
        check=True, capture_output=True, timeout=20,
    )
    info = json.loads(probe.stdout)
    video = next(stream for stream in info["streams"] if stream["codec_type"] == "video")
    assert (video["width"], video["height"], video["codec_name"]) == (1080, 1920, "h264")
    assert video["r_frame_rate"] == "30/1"
    assert any(stream["codec_name"] == "aac" for stream in info["streams"])
    assert 0.9 <= float(info["format"]["duration"]) <= 1.2
    assert client.get(path + "/download?approval_id=fake", headers=HEADERS).status_code == 403
    assert client.post(path + "/approve", json={"reviewed_digest": digest}).status_code == 401
    assert client.post(path + "/approve", json={"reviewed_digest": "bad"},
                       headers=HEADERS).status_code == 403
    approval = client.post(path + "/approve", json={"reviewed_digest": digest}, headers=HEADERS)
    assert approval.status_code == 200
    identifier = approval.json()["approval_id"]
    download = path + "/download?approval_id=" + identifier
    assert client.get(download).status_code == 401
    assert client.get(download, headers=HEADERS).content == review.content
    assert "attachment" in client.get(download, headers=HEADERS).headers["content-disposition"]
    asset_path = vault.resolve(Asset(**result["manifest"]["asset"]))
    asset_path.write_bytes(b"tampered")
    assert client.get(download, headers=HEADERS).status_code == 403
    asset_path.write_bytes(review.content)
    service.center.revoke(TOKEN, identifier, "withdrawn")
    assert client.get(download, headers=HEADERS).status_code == 403
    approval = client.post(path + "/approve", json={"reviewed_digest": digest}, headers=HEADERS)
    identifier = approval.json()["approval_id"]
    service.center.revoke(TOKEN, request["script_id"], "script withdrawn")
    assert client.get(path + "/download?approval_id=" + identifier,
                      headers=HEADERS).status_code == 403


def test_stale_revision_and_invalid_media(setup):
    vault, service, request, drafts = setup
    studio = MediaStudio(vault)
    with pytest.raises(ValueError):
        studio.render(TOKEN, "rev1", request["brief"],
                      dict(request["package"], format="article"), request["script_id"])
    with pytest.raises(PermissionError):
        studio.render(TOKEN, "rev1", request["brief"],
                      dict(request["package"], caption="changed"), request["script_id"])
    result = studio.render(TOKEN, **request)
    identifier = result["render_id"]
    approval = studio.approve(TOKEN, identifier, result["manifest"]["asset"]["digest"])
    service.prepare("campaign", "rev2", request["brief"], drafts, expected_previous="rev1")
    with pytest.raises(PermissionError):
        studio.download(TOKEN, identifier, approval)
    with pytest.raises(PermissionError):
        studio.review(TOKEN, identifier)


def test_studio_unconfigured(setup, monkeypatch):
    _, _, request, _ = setup
    monkeypatch.delenv("MHA_STUDIO_VAULT")
    assert TestClient(app).post(BASE + "/render", json=request, headers=HEADERS).status_code == 503


def test_narration_policy(setup):
    vault, _, request, _ = setup
    studio = MediaStudio(vault)
    brief, package = request["brief"], request["package"]
    for changes in ({"provider": "espeak"}, {"provider": "unknown"},
                    {"quality_reviewed": False}, {"purpose": "fixture"}, {"digest": "bad"}):
        bad = dict(brief, narration=dict(brief["narration"], **changes))
        with pytest.raises(PermissionError):
            studio.render(TOKEN, "rev1", bad, package, request["script_id"])
    with pytest.raises(PermissionError):
        studio._narration_gate({k: v for k, v in brief.items() if k != "narration"}, package)
    for provider in ("elevenlabs", "fish_audio", "human_recording"):
        studio._narration_gate(dict(brief, narration=dict(brief["narration"], provider=provider)),
                              package)
