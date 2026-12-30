import pytest
from pydantic import ValidationError

from app.contracts import (
    Finding,
    FindingStatus,
    ImageReading,
    OcrLine,
    Rule,
    RuleResult,
    VisionReading,
)


def finding(status: FindingStatus) -> Finding:
    return Finding(rule_id="r", kind="missing", status=status, explanation="No revision history")


@pytest.mark.parametrize(
    ("statuses", "failure", "outcome"),
    [
        ([], None, "passed"),
        (["dismissed"], None, "passed"),
        (["needs_review"], None, "needs_review"),
        (["needs_review", "confirmed"], None, "violated"),
        ([], "refused", "not_checked"),
        (["needs_review"], "refused", "not_checked"),
        (["confirmed"], "refused", "violated"),
    ],
)
def test_outcome_follows_from_findings(statuses, failure, outcome):
    result = RuleResult.from_findings("r", [finding(status) for status in statuses], failure)
    assert result.outcome == outcome
    assert result.not_checked_reason == failure


@pytest.mark.parametrize(
    "fields",
    [{"not_checked_reason": "timeout"}, {"findings": [finding("needs_review")]}],
)
def test_incomplete_or_open_check_cannot_be_marked_passed(fields):
    with pytest.raises(ValidationError):
        RuleResult(rule_id="r", outcome="passed", **fields)


def test_quote_finding_needs_a_location():
    with pytest.raises(ValidationError):
        Finding(rule_id="r", kind="quote", status="confirmed", explanation="x", quote="50 km")


def test_rule_cannot_be_approved_without_a_guide():
    with pytest.raises(ValidationError):
        Rule(text="No performance figures", approved=True)


LINE = OcrLine(text="50 km", confidence=0.99, low_confidence=False)
VISION = VisionReading(transcription="50 km", description="A label", unreadable=[])


@pytest.mark.parametrize(
    ("ocr", "vision", "status"),
    [
        ([LINE], VISION, "checked"),
        ([], VISION, "checked"),
        ([LINE], None, "partly_checked"),
        (None, VISION, "partly_checked"),
        (None, None, "not_checked"),
    ],
)
def test_image_status_follows_from_the_readers(ocr, vision, status):
    reading = ImageReading(ocr=ocr, vision=vision)
    assert reading.status == status
    assert ImageReading.model_validate_json(reading.model_dump_json()).status == status


def test_a_problem_keeps_a_picture_from_counting_as_checked():
    reading = ImageReading(ocr=[LINE], vision=VISION, problems=["Only the first page was read."])
    assert reading.status == "partly_checked"


def test_quote_found_only_in_a_description_cannot_be_confirmed():
    fields = {"rule_id": "r", "kind": "quote", "explanation": "x", "block_id": "b", "quote": "q"}
    with pytest.raises(ValidationError):
        Finding(**fields, status="confirmed", quote_sources=["vision_description"])
    Finding(**fields, status="needs_review", quote_sources=["vision_description"])
    Finding(**fields, status="confirmed", quote_sources=["ocr", "vision_description"])
