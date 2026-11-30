import pytest

from content_os.studio import (
    ReviewReceipt,
    SharedBrain,
    assert_release_disabled,
    check_review,
    fingerprint,
    production_brief,
    queue_production_brief,
)


def test_shared_handoff():
    brain = SharedBrain()
    inputs = {"revision": 1}
    assert brain.lookup("research", "researcher", inputs) is None
    entry = brain.complete("research", "researcher", inputs, "reference IDs")
    assert brain.lookup("research", "researcher", inputs) == entry
    assert brain.lookup("research", "reviewer", inputs) is None
    assert brain.lookup("research", "researcher", {"revision": 2}) is None
    assert brain.complete("research", "researcher", inputs, "reference IDs") == entry
    with pytest.raises(ValueError):
        brain.complete("research", "researcher", inputs, "different")


def test_brief():
    brief = production_brief("MASLD", ["short", "short"], ["source-1"], dustin=True)
    assert brief["formats"] == ["short"]
    assert "not a physician" in brief["spoken_disclaimer"]
    assert brief["status"] == "draft"
    assert "patient–physician" in brief["written_disclaimer"]
    assert not production_brief("MASLD", ["short"], ["source-1"], dustin=False)[
        "spoken_disclaimer"
    ]
    with pytest.raises(ValueError):
        production_brief("MASLD", ["short"], [], dustin=False)


def test_review_binding():
    snapshot = {"script": "draft"}
    receipt = ReviewReceipt("script", fingerprint(snapshot), "reviewer")
    check_review("script", snapshot, receipt)
    for wrong in (None, ReviewReceipt("script", fingerprint(snapshot), "")):
        with pytest.raises(PermissionError):
            check_review("script", snapshot, wrong)
    with pytest.raises(PermissionError):
        check_review("export", snapshot, receipt)
    with pytest.raises(PermissionError):
        check_review("script", {"script": "changed"}, receipt)
    with pytest.raises(ValueError):
        check_review("unknown", snapshot, receipt)
    with pytest.raises(PermissionError):
        assert_release_disabled()


@pytest.mark.parametrize("edit", ["written_disclaimer", "source_ids"])
def test_production_handoff_requires_review_after_brief_edit(edit):
    brain = SharedBrain()
    brief = production_brief("MASLD", ["short"], ["source-1"], dustin=True)
    original = ReviewReceipt("script", fingerprint(brief), "test-human-reviewer")
    queue_production_brief(brain, brief, original)

    if edit == "source_ids":
        brief["source_ids"].append("source-2")
    else:
        brief["written_disclaimer"] += " Discuss questions with your clinician."

    with pytest.raises(PermissionError):
        queue_production_brief(brain, brief, original)
    assert brain.lookup("production", "producer", brief) is None

    revised = ReviewReceipt("script", fingerprint(brief), "test-human-reviewer")
    handoff = queue_production_brief(brain, brief, revised)
    assert brain.lookup("production", "producer", brief) == handoff
    assert handoff.input_hash == revised.snapshot_hash
    with pytest.raises(PermissionError):
        assert_release_disabled()


def test_general_handoff_cannot_queue_production():
    brain = SharedBrain()
    brief = production_brief("MASLD", ["short"], ["source-1"], dustin=True)
    with pytest.raises(PermissionError):
        brain.complete("production", "producer", brief, "queued")
    assert brain.lookup("production", "producer", brief) is None


@pytest.mark.parametrize("refs", [[""], ["  "], ["source-1", "\t"]])
def test_brief_rejects_blank_evidence_ids(refs):
    with pytest.raises(ValueError):
        production_brief("MASLD", ["short"], refs, dustin=True)
