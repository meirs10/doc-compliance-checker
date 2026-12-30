import json

import pytest

from app.contracts import Block, ParsedDocument, Rule, RuleGuide
from evals.verdict import cases as cases_module
from evals.verdict.cases import MISSING, Case, load_cases
from evals.verdict.score import lower_bound, outcomes, score, sign_test


def make_case(labels: list[dict], expected: str = "violated") -> Case:
    blocks = [Block(id=f"b{n}", kind="paragraph", text=f"text {n}") for n in range(5)]
    guide = RuleGuide(
        interpretation="x", scope="passage", counts=[], does_not_count=[], tricky_examples=[]
    )
    return Case(
        document=ParsedDocument(id="d", filename="d", blocks=blocks, token_count=5),
        rule=Rule(id="r", text="x", guide=guide, approved=True),
        expected=expected,
        labels=labels,
        flagged=None,
    )


def answer(*found: tuple[str | None, int], failure: str | None = None) -> list[dict]:
    problems = [
        {
            "block_id": block,
            "quote": f"text {block[1:]}" if block else None,
            "explanation": "x",
            "confidence": confidence,
        }
        for block, confidence in found
    ]
    return [{"case": "d/r", "problems": problems, "failure": failure, "seconds": 1}]


def label(verdict: str, block: str | None) -> dict:
    return {"verdict": verdict, "block": block} if block else {"verdict": verdict, "missing": True}


def test_labels_decide_what_counts():
    case = make_case(
        [
            label("violation", "b0"),
            label("violation", "b1"),
            label("allowed", "b1"),
            label("violation", "b4"),
            label("debatable", "b2"),
            label("allowed", "b3"),
        ]
    )

    scored = score(answer(("b0", 20), ("b0", 90), ("b1", 30), ("b2", 90), ("b3", 50)), [case])

    assert scored.violations == {("d/r", "b0"): 90, ("d/r", "b1"): 30, ("d/r", "b4"): None}
    assert scored.false_alarms == {("d/r", "b3"): 50}
    assert scored.found(40) == {("d/r", "b0")}


def test_missing_content_is_scored_like_a_block():
    assert score(answer((None, 80)), [make_case([label("violation", None)])]).violations == {
        ("d/r", MISSING): 80
    }
    assert score(answer((None, 80)), [make_case([])]).false_alarms == {("d/r", MISSING): 80}


@pytest.mark.parametrize(
    ("found", "failure", "potential", "outcome"),
    [
        ([("b0", 30)], None, 10, "needs_review"),
        ([("b0", 30)], None, 40, "passed"),
        ([("b0", 80)], None, 40, "violated"),
        ([], "declined", 10, "not_checked"),
    ],
)
def test_the_cutoff_changes_what_the_app_shows(found, failure, potential, outcome):
    results = outcomes(answer(*found, failure=failure), [make_case([])], potential)

    assert results["d/r"].outcome == outcome


def test_statistics():
    assert lower_bound(100, 100) == pytest.approx(0.963, abs=0.001)
    assert sign_test(0, 0) == 1
    assert sign_test(0, 6) == pytest.approx(0.031, abs=0.001)


def test_the_dataset_loads_with_the_right_route():
    cases = load_cases()
    first_pass = json.loads(cases_module.FIRST_PASS.read_text(encoding="utf-8"))["checks"]

    assert len(cases) == 35
    assert sum(case.route == "candidates" for case in cases) == len(first_pass) == 20
    for case in cases:
        known = {block.id for block in case.document.blocks} | {MISSING}
        assert case.places("violation") <= known
        assert set(case.flagged or []) <= known
        assert bool(case.places("violation")) == (case.expected == "violated")
