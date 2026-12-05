from dataclasses import replace

import pytest

from content_os.social.v2 import (
    AGENTS,
    DESTINATIONS,
    INSTAGRAM_MODULES,
    Asset,
    analytics_snapshot,
    draft_package,
    publish,
    review_preview,
)
from content_os.studio import ReviewReceipt, fingerprint, production_brief


def test_assets(tmp_path):
    path = tmp_path / "asset"
    path.write_bytes(b"test")
    asset = Asset.from_local("asset", path, "authorized")
    assert len(asset.digest) == 64
    for changed in (
        {"asset_id": ""},
        {"license_note": ""},
        {"digest": "bad"},
        {"digest": "z" * 64},
    ):
        with pytest.raises(ValueError):
            replace(asset, **changed)


def test_drafts_and_reviews():
    brief = production_brief("Topic", ["short"], ["source"], dustin=True)
    brief.update(
        script="script", storyboard="storyboard", asset_licenses="authorized",
        safety_review="reviewed", claim_map={"claim": ["source"]},
    )
    asset = Asset("video", "a" * 64, "authorized")
    kwargs = {"title": "Title", "caption": "Caption", "cta": "Learn"}
    assert len(INSTAGRAM_MODULES) == 13
    for destination, (platform, _) in DESTINATIONS.items():
        package = draft_package(destination, brief, (asset,), **kwargs)
        assert package["format"] == AGENTS[platform][0]
        assert ("template" in package) == (package["format"] in {
            "short", "reel", "video", "video_post",
        })
        assert not package["publish_enabled"]
        assert not package["paid_api_enabled"]
        script = ReviewReceipt("script", fingerprint(brief), "reviewer")
        receipt = ReviewReceipt("export", fingerprint(package), "reviewer")
        assert review_preview(package, brief, script, receipt)["status"] == "review_preview_only"
        with pytest.raises(PermissionError):
            review_preview(package, brief, None, receipt)
        with pytest.raises(PermissionError):
            review_preview(package, brief, script, None)
        for key, value in (
            ("caption", "new"), ("destination", "other"), ("assets", []),
            ("title", "new"), ("cta", "new"), ("template", {}),
        ):
            with pytest.raises(PermissionError):
                review_preview(dict(package, **{key: value}), brief, script, receipt)
        changed = dict(brief, script="new")
        new_script = ReviewReceipt("script", fingerprint(changed), "reviewer")
        with pytest.raises(PermissionError):
            review_preview(package, changed, new_script, receipt)
    with pytest.raises(ValueError):
        draft_package("unknown", brief, (asset,), **kwargs)
    for assets in ((), (asset, asset)):
        with pytest.raises(ValueError):
            draft_package("youtube", brief, assets, **kwargs)
    with pytest.raises(ValueError):
        draft_package("youtube", brief, (asset,), title="", caption="c", cta="c")
    with pytest.raises(PermissionError):
        publish(package, receipt)


def test_manual_analytics():
    assert analytics_snapshot("youtube", "2026-12", {"views": 0})["source"] == (
        "manual_unverified"
    )
    for dest, period, metrics in (
        ("other", "period", {"views": 1}),
        ("youtube", "", {"views": 1}),
        ("youtube", "period", {}),
        ("youtube", "period", {"views": -1}),
        ("youtube", "period", {"views": True}),
        ("youtube", "period", {"unknown": 1}),
    ):
        with pytest.raises(ValueError):
            analytics_snapshot(dest, period, metrics)


def test_fresh_receipt_cannot_validate_malformed_package():
    brief = production_brief("Topic", ["short"], ["source"], dustin=True)
    brief.update(
        script="script", storyboard="storyboard", asset_licenses="authorized",
        safety_review="reviewed", claim_map={"claim": ["source"]},
    )
    script = ReviewReceipt("script", fingerprint(brief), "reviewer")
    package = draft_package(
        "youtube", brief, (Asset("video", "a" * 64, "authorized"),),
        title="Title", caption="Caption", cta="Learn",
    )
    for changes in (
        {"destination": "unknown"},
        {"destination_url": "https://example.com"},
        {"platform": "other"},
        {"assets": []},
        {"assets": [{"asset_id": "video", "digest": "bad", "license_note": "ok"}]},
        {"assets": None},
        {"publish_enabled": True},
        {"paid_api_enabled": True},
        {"template": {}},
        {"caption": ""},
        {"unexpected": "field"},
    ):
        modified = dict(package, **changes)
        receipt = ReviewReceipt("export", fingerprint(modified), "reviewer")
        with pytest.raises(PermissionError):
            review_preview(modified, brief, script, receipt)
        with pytest.raises(PermissionError):
            publish(modified, receipt)
    for field in ("written_disclaimer", "source_ids"):
        revised = dict(brief, **{field: "" if field == "written_disclaimer" else []})
        with pytest.raises(ValueError):
            review_preview(package, revised, script, None)
    updated = dict(brief, source_ids=["source", "another"])
    with pytest.raises(PermissionError):
        review_preview(package, updated, script, None)
    with pytest.raises(PermissionError):
        publish(package, ReviewReceipt("publish", fingerprint(package), "reviewer"))


def test_substack_profile_destination():
    assert DESTINATIONS["substack"] == (
        "substack", "https://substack.com/@themetabolichealthacademy",
    )
