import pytest

from content_os.studio_store import DurableHandoffs


def test_restart_and_revision(tmp_path):
    path = tmp_path / "handoffs.sqlite3"
    first = DurableHandoffs(path)
    inputs = {"topic": "synthetic example", "evidence_revision": 1}
    assert first.lookup("research", "researcher", inputs) is None
    entry = first.complete("research", "researcher", inputs, "synthetic reference")
    second = DurableHandoffs(path)
    assert second.lookup("research", "researcher", inputs) == entry
    assert second.complete("research", "researcher", inputs, entry.result) == entry
    assert second.lookup("research", "reviewer", inputs) is None
    assert second.lookup("research", "researcher", {"evidence_revision": 2}) is None
    with pytest.raises(ValueError):
        second.complete("research", "researcher", inputs, "conflicting result")
    assert first.lookup("research", "researcher", inputs) == entry


@pytest.mark.parametrize("task", ["production", "export", "publish", "unknown"])
def test_release_tasks_blocked(tmp_path, task):
    store = DurableHandoffs(tmp_path / "handoffs.sqlite3")
    with pytest.raises(PermissionError):
        store.complete(task, "agent", {}, "test")
    assert store.lookup(task, "agent", {}) is None


def test_owner_required(tmp_path):
    store = DurableHandoffs(tmp_path / "handoffs.sqlite3")
    with pytest.raises(ValueError):
        store.complete("research", " ", {}, "test")
