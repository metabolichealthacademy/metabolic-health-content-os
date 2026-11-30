from dataclasses import replace

import pytest

from content_os.social.planning import ReleasePlan


def test_preview_is_disabled_and_changes_invalidate_fingerprint():
    plan = ReleasePlan("rev1", "test-account", "Educational caption", ("a" * 64,))
    assert plan.dry_run()["publish_enabled"] is False
    assert plan.dry_run()["status"] == "preview_only"
    assert plan.fingerprint() == plan.fingerprint()
    for changed in (
        replace(plan, caption="Changed"),
        replace(plan, account_id="other"),
        replace(plan, revision="rev2"),
        replace(plan, asset_sha256=("b" * 64,)),
    ):
        assert changed.fingerprint() != plan.fingerprint()


def test_invalid_asset_is_rejected():
    with pytest.raises(ValueError):
        ReleasePlan("rev1", "test-account", "Caption", ("invalid",))


def test_unsupported_platform_is_rejected():
    with pytest.raises(ValueError):
        ReleasePlan("rev1", "test-account", "Caption", ("a" * 64,), "other")
