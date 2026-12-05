import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from content_os.api import social_approvals
from content_os.main import app
from content_os.persistence.database import build_engine, initialize_database
from content_os.social.approvals import ApprovalCenter, authenticate
from content_os.social.v2 import Asset, draft_package, publish
from content_os.studio import production_brief

TOKEN = "a" * 48
OTHER = "b" * 48


@pytest.fixture
def setup_center(tmp_path, monkeypatch):
    engine = build_engine(f"sqlite:///{tmp_path / 'approvals.db'}")
    initialize_database(engine)
    monkeypatch.setenv("MHA_REVIEWER_DIGESTS", json.dumps({
        "reviewer": sha256(TOKEN.encode()).hexdigest(),
        "other": sha256(OTHER.encode()).hexdigest(),
    }))
    monkeypatch.setattr(social_approvals, "get_engine", lambda: engine)
    brief = production_brief("Topic", ["short"], ["source"], dustin=True)
    brief.update(
        script="script", storyboard="storyboard", asset_licenses="authorized",
        safety_review="reviewed", claim_map={"claim": ["source"]},
    )
    package = draft_package(
        "youtube", brief, (Asset("video", "a" * 64, "authorized"),),
        title="Title", caption="Caption", cta="Learn",
    )
    ApprovalCenter(engine).register_revision(
        "campaign", "rev1", brief, [package], expected_previous=None,
    )
    yield engine, brief, package
    engine.dispose()


def test_persistence_and_revocation(setup_center):
    engine, brief, package = setup_center
    center = ApprovalCenter(engine)
    script = center.approve_script(TOKEN, "rev1", brief)
    export = center.approve_package(OTHER, "rev1", brief, package, script)
    reopened = ApprovalCenter(engine)
    assert not reopened.preview(TOKEN, "rev1", brief, package, export)["publish_enabled"]
    assert len(reopened.history(TOKEN, "rev1")) == 2
    for revision, changed_brief, changed_package in (
        ("rev2", brief, package),
        ("rev1", dict(brief, source_ids=["source", "new"]), package),
        ("rev1", brief, dict(package, caption="changed")),
        ("rev1", brief, dict(package, destination="x")),
    ):
        with pytest.raises(PermissionError):
            reopened.preview(TOKEN, revision, changed_brief, changed_package, export)
    with pytest.raises(PermissionError):
        reopened.revoke(OTHER, script, "not my approval")
    reopened.revoke(TOKEN, script, "new evidence")
    with pytest.raises(PermissionError):
        reopened.preview(TOKEN, "rev1", brief, package, export)
    with pytest.raises(PermissionError):
        reopened.approve_package(TOKEN, "rev1", brief, package, script)
    with pytest.raises(PermissionError):
        reopened.revoke(TOKEN, script, "repeat")
    assert any(row["revocation"] for row in reopened.history(TOKEN, "rev1"))
    assert not reopened.history(TOKEN, "unknown")
    with pytest.raises(PermissionError):
        publish(package, export)


def test_authentication_and_invalid_input(setup_center, monkeypatch):
    engine, brief, package = setup_center
    center = ApprovalCenter(engine)
    assert authenticate(TOKEN) == "reviewer"
    for token in ("", "c" * 48, "x" * 513):
        with pytest.raises(PermissionError):
            center.approve_script(token, "rev1", brief)
    with pytest.raises(ValueError):
        center.approve_script(TOKEN, " ", brief)
    with pytest.raises(ValueError):
        center.approve_script(TOKEN, "rev1", dict(brief, written_disclaimer=""))
    with pytest.raises(PermissionError):
        center.approve_package(TOKEN, "rev1", brief, package, "missing")
    with pytest.raises(ValueError):
        center.revoke(TOKEN, "missing", " ")
    with pytest.raises(PermissionError):
        center.revoke(TOKEN, "missing", "reason")
    for config in ("bad json", "[]", "{}"):
        monkeypatch.setenv("MHA_REVIEWER_DIGESTS", config)
        with pytest.raises(PermissionError):
            authenticate(TOKEN)


def test_authenticated_api(setup_center):
    _, brief, package = setup_center
    client = TestClient(app)
    base = "/api/v1/social/approvals"
    headers = {"Authorization": f"Bearer {TOKEN}"}
    body = {"revision": "rev1", "brief": brief}
    assert client.post(f"{base}/script", json=body).status_code == 401
    assert client.post(
        f"{base}/script", json=dict(body, actor_id="forged"), headers=headers,
    ).status_code == 422
    assert client.post(
        f"{base}/script", json=dict(body, brief={}), headers=headers,
    ).status_code == 422
    script = client.post(f"{base}/script", json=body, headers=headers)
    assert script.status_code == 201
    payload = dict(body, package=package, script_id=script.json()["id"])
    export = client.post(f"{base}/package", json=payload, headers=headers)
    assert export.status_code == 201
    identifier = export.json()["id"]
    preview = dict(body, package=package, package_id=identifier)
    assert client.post(f"{base}/preview", json=preview, headers=headers).status_code == 200
    assert client.get(f"{base}/history/rev1").status_code == 401
    assert len(client.get(f"{base}/history/rev1", headers=headers).json()) == 2
    assert client.post(
        f"{base}/{identifier}/revoke", json={"reason": "revision"}, headers=headers,
    ).status_code == 200
    assert client.post(f"{base}/preview", json=preview, headers=headers).status_code == 403
    assert client.post(f"{base}/publish", json=preview, headers=headers).status_code == 404


def test_removed_reviewer_blocks_dependent_preview(setup_center, monkeypatch):
    engine, brief, package = setup_center
    center = ApprovalCenter(engine)
    script = center.approve_script(TOKEN, "rev1", brief)
    export = center.approve_package(OTHER, "rev1", brief, package, script)
    monkeypatch.setenv("MHA_REVIEWER_DIGESTS", json.dumps({
        "other": sha256(OTHER.encode()).hexdigest(),
    }))
    with pytest.raises(PermissionError):
        center.preview(OTHER, "rev1", brief, package, export)


def test_invalid_allowlist_fails_closed(setup_center, monkeypatch):
    digest = sha256(TOKEN.encode()).hexdigest()
    monkeypatch.setenv("MHA_REVIEWER_DIGESTS", '{"reviewer":"a","reviewer":"b"}')
    with pytest.raises(PermissionError):
        authenticate(TOKEN)
    for entries in (
        {"reviewer": digest, "other": digest},
        {"reviewer": digest, "other": "é" * 64},
        {"reviewer": digest, " bad ": "b" * 64},
    ):
        monkeypatch.setenv("MHA_REVIEWER_DIGESTS", json.dumps(entries))
        with pytest.raises(PermissionError):
            authenticate(TOKEN)


def test_concurrent_revocation(setup_center):
    engine, brief, package = setup_center
    center = ApprovalCenter(engine)
    script = center.approve_script(TOKEN, "rev1", brief)
    export = center.approve_package(OTHER, "rev1", brief, package, script)

    def revoke():
        try:
            center.revoke(TOKEN, script, "withdrawn")
            return True
        except PermissionError:
            return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [executor.submit(revoke) for _ in range(2)]
        assert sorted(item.result() for item in results) == [False, True]
    with pytest.raises(PermissionError):
        center.preview(OTHER, "rev1", brief, package, export)
    history = center.history(OTHER, "rev1")
    assert len(history) == 2
    assert sum(row["revocation"] is not None for row in history) == 1


def test_superseded_revision_cannot_be_replayed(setup_center):
    engine, brief, package = setup_center
    center = ApprovalCenter(engine)
    script = center.approve_script(TOKEN, "rev1", brief)
    export = center.approve_package(OTHER, "rev1", brief, package, script)
    with pytest.raises(PermissionError):
        center.approve_package(TOKEN, "rev1", brief, dict(package, caption="new"), script)
    with pytest.raises(PermissionError):
        center.register_revision("campaign", "rev2", brief, [package], expected_previous=None)
    center.register_revision("campaign", "rev2", brief, [package], expected_previous="rev1")
    with pytest.raises(PermissionError):
        center.preview(TOKEN, "rev1", brief, package, export)
    with pytest.raises(PermissionError):
        center.approve_script(TOKEN, "rev1", brief)
    with pytest.raises(PermissionError):
        center.register_revision("campaign", "rev1", brief, [package], expected_previous="rev2")
    script2 = center.approve_script(TOKEN, "rev2", brief)
    export2 = center.approve_package(OTHER, "rev2", brief, package, script2)
    assert not center.preview(TOKEN, "rev2", brief, package, export2)["publish_enabled"]


def test_retired_alias_cannot_be_reactivated(setup_center, monkeypatch):
    engine, brief, package = setup_center
    center = ApprovalCenter(engine)
    script = center.approve_script(TOKEN, "rev1", brief)
    export = center.approve_package(OTHER, "rev1", brief, package, script)
    center.retire_reviewer("reviewer", "offboarded")
    monkeypatch.setenv("MHA_REVIEWER_DIGESTS", json.dumps({
        "reviewer": sha256(("z" * 48).encode()).hexdigest(),
        "other": sha256(OTHER.encode()).hexdigest(),
    }))
    with pytest.raises(PermissionError):
        center.approve_script("z" * 48, "rev1", brief)
    with pytest.raises(PermissionError):
        center.preview(OTHER, "rev1", brief, package, export)
    with pytest.raises(PermissionError):
        center.retire_reviewer("reviewer", "again")
    assert len(center.history(OTHER, "rev1")) == 2


def test_concurrent_revision_registration(setup_center):
    engine, brief, package = setup_center
    center = ApprovalCenter(engine)

    def register(revision):
        try:
            center.register_revision(
                "campaign", revision, brief, [package], expected_previous="rev1",
            )
            return True
        except PermissionError:
            return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(register, ("rev2", "rev3"))) == [False, True]
