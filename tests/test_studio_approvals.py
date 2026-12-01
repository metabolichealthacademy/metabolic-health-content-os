import pytest

from content_os.studio_approvals import ApprovalCenter

PASSWORD = "synthetic-test-password"


def test_owner_setup(tmp_path):
    center = ApprovalCenter(tmp_path / "approvals.sqlite3")
    with pytest.raises(ValueError):
        center.initialize_owner("owner", "short")
    center.initialize_owner("owner", PASSWORD)
    with pytest.raises(PermissionError):
        center.initialize_owner("replacement", PASSWORD)


def test_authenticated_decisions_and_revision(tmp_path):
    path = tmp_path / "approvals.sqlite3"
    center = ApprovalCenter(path)
    fields = dict(project="test", gate="script", revision="1", snapshot={"script": "draft"})
    assert not center.is_approved(**fields)
    with pytest.raises(PermissionError):
        center.record(**fields, decision="approve", password=PASSWORD)
    center.initialize_owner("owner", PASSWORD)
    with pytest.raises(PermissionError):
        center.record(**fields, decision="approve", password="wrong")
    center.record(**fields, decision="approve", password=PASSWORD)
    center = ApprovalCenter(path)
    assert center.is_approved(**fields)
    for change in (
        {"gate": "export"}, {"gate": "publish"}, {"project": "other"},
        {"revision": "2"}, {"snapshot": {"script": "changed"}},
    ):
        assert not center.is_approved(**(fields | change))
    center.record(**fields, decision="reject", password=PASSWORD)
    assert not center.is_approved(**fields)
    center.record(**(fields | {"revision": "2"}), decision="approve", password=PASSWORD)
    assert not center.is_approved(**fields)


def test_invalid_decisions(tmp_path):
    center = ApprovalCenter(tmp_path / "approvals.sqlite3")
    fields = dict(project="test", gate="script", revision="1", snapshot={})
    for change in ({"gate": "unknown"}, {"project": ""}, {"revision": ""}):
        with pytest.raises(ValueError):
            center.record(**(fields | change), decision="approve", password=PASSWORD)
    with pytest.raises(ValueError):
        center.record(**fields, decision="unknown", password=PASSWORD)
    with pytest.raises(ValueError):
        center.is_approved(**(fields | {"gate": "unknown"}))
