import pytest
from pydantic import ValidationError

from app.contracts import Finding, FindingStatus, Rule, RuleResult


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
