import pytest

from content_os.studio import (
    ReviewReceipt,
    SharedBrain,
    assert_release_disabled,
    check_brief_review,
    check_review,
    fingerprint,
    production_brief,
    queue_production_brief,
    validate_reviewable_brief,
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


def complete_brief():
    brief = production_brief("MASLD", ["short"], ["source-1"], dustin=True)
    brief.update(
        script="Synthetic educational script",
        storyboard="Synthetic storyboard",
        asset_licenses="Synthetic license record",
        safety_review="Synthetic review record",
        claim_map={"Synthetic claim": ["source-1"]},
    )
    return brief


@pytest.mark.parametrize("edit", ["written_disclaimer", "source_ids", "script"])
def test_production_handoff_requires_review_after_brief_edit(edit):
    brain = SharedBrain()
    brief = complete_brief()
    original = ReviewReceipt("script", fingerprint(brief), "test-human-reviewer")
    check_brief_review(brief, original)

    if edit == "source_ids":
        brief["source_ids"].append("source-2")
    else:
        brief[edit] += " Revised."

    with pytest.raises(PermissionError):
        check_brief_review(brief, original)
    revised = ReviewReceipt("script", fingerprint(brief), "test-human-reviewer")
    check_brief_review(brief, revised)
    for receipt in (None, original, revised):
        with pytest.raises(PermissionError):
            queue_production_brief(brain, brief, receipt)
    assert brain.lookup("production", "producer", brief) is None


@pytest.mark.parametrize("field", [
    "topic", "formats", "source_ids", "script", "storyboard",
    "asset_licenses", "safety_review", "claim_map", "written_disclaimer",
    "spoken_disclaimer", "dustin",
])
def test_incomplete_brief_rejected(field):
    brief = complete_brief()
    del brief[field]
    with pytest.raises(ValueError):
        validate_reviewable_brief(brief)


def test_unlisted_claim_source_rejected():
    brief = complete_brief()
    brief["claim_map"] = {"Synthetic claim": ["unlisted"]}
    with pytest.raises(ValueError):
        validate_reviewable_brief(brief)


@pytest.mark.parametrize("task", ["production", "export", "publish", "unknown"])
def test_direct_record_cannot_bypass_release_lock(task):
    brain = SharedBrain()
    with pytest.raises(PermissionError):
        brain._record(task, "agent", fingerprint({}), "queued")
    with pytest.raises(PermissionError):
        brain.complete(task, "agent", {}, "queued")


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


def test_video_editorial_guidance_is_format_specific_and_advisory():
    short = production_brief("Example", ["short"], ["source"], dustin=True)
    long = production_brief("Example", ["long-form"], ["source"], dustin=True)
    both = production_brief("Example", ["YouTube Shorts", "youtube-long"], ["source"], dustin=True)
    assert set(short["video_editorial_guidance"]) == {"short"}
    assert set(long["video_editorial_guidance"]) == {"long"}
    assert set(both["video_editorial_guidance"]) == {"long", "short"}
    assert "75–105" in str(long["video_editorial_guidance"])
    assert "75–105" not in str(short["video_editorial_guidance"])
    assert "1–2 seconds" in str(short["video_editorial_guidance"])
    assert "disclosures" in str(both["video_editorial_guidance"])
    assert both["status"] == "draft"
    assert "not a physician" in both["spoken_disclaimer"]
    assert "patient–physician" in both["written_disclaimer"]
    for fmt in ("newsletter", "article", "carousel", "infographic"):
        brief = production_brief("Example", [fmt], ["source"], dustin=False)
        assert "video_editorial_guidance" not in brief


def test_video_guidance_edit_invalidates_exact_review():
    brief = complete_brief()
    receipt = ReviewReceipt("script", fingerprint(brief), "test-human-reviewer")
    check_brief_review(brief, receipt)
    brief["video_editorial_guidance"]["short"].append("Revised guidance")
    with pytest.raises(PermissionError):
        check_brief_review(brief, receipt)
    with pytest.raises(PermissionError):
        queue_production_brief(SharedBrain(), brief, receipt)
