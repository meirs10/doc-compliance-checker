"""Compares the saved verdicts with the labels. Free: it calls no LLM.

Run: uv run python -m evals.verdict.score [--mistakes] [--unlabelled]
"""

import argparse
import json
from dataclasses import dataclass
from math import comb, sqrt
from statistics import median

from app.contracts import RuleResult
from app.judging.verdict import PROBLEM_FROM, Problem, Verdict, contains_quote, to_result
from evals.verdict.cases import MISSING, Case, load_cases
from evals.verdict.run import RESULTS_DIR

POTENTIAL_CUTOFFS = (10, 40)
SWEEP = (1, 10, 20, 30, 40, 50, 60, 70, 75, 80, 85, 90, 95)

Place = tuple[str, str]
"""Case and block (or MISSING)."""


@dataclass(frozen=True)
class Scored:
    """One model's answers next to the labels. Debatable places are left out."""

    violations: dict[Place, int | None]
    """Confidence given to each labelled violation. None if it was not reported."""
    false_alarms: dict[Place, int]
    """Confidence of everything else that was reported."""

    def found(self, cutoff: int) -> set[Place]:
        return {p for p, c in self.violations.items() if c is not None and c >= cutoff}

    def wrong(self, cutoff: int) -> set[Place]:
        return {p for p, c in self.false_alarms.items() if c >= cutoff}


def score(checks: list[dict], cases: list[Case]) -> Scored:
    """A block reported several times counts once, with its highest confidence."""
    violations: dict[Place, int | None] = {}
    false_alarms: dict[Place, int] = {}
    answers = {check["case"]: check["problems"] for check in checks}
    for case in cases:
        reported: dict[str, int] = {}
        for problem in answers[case.id]:
            block = problem["block_id"] or MISSING
            reported[block] = max(problem["confidence"], reported.get(block, 0))
        expected = case.places("violation")
        for block in expected:
            violations[case.id, block] = reported.get(block)
        for block in reported.keys() - expected - case.places("debatable"):
            false_alarms[case.id, block] = reported[block]
    return Scored(violations, false_alarms)


def lower_bound(found: int, total: int) -> float:
    """The lowest true share that fits the result (95% Wilson interval)."""
    share, z = found / total, 1.96
    middle = share + z * z / (2 * total)
    return (middle - z * sqrt(share * (1 - share) / total + z * z / (4 * total**2))) / (
        1 + z * z / total
    )


def sign_test(only_a: int, only_b: int) -> float:
    """How likely a split this uneven is if both models are equally good."""
    n = only_a + only_b
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(only_a, only_b) + 1)) / 2**n)


def outcomes(checks: list[dict], cases: list[Case], potential: int) -> dict[str, RuleResult]:
    """What the app would show for each rule, by the app's own code."""
    answers = {check["case"]: check for check in checks}
    results = {}
    for case in cases:
        problems = [Problem(**problem) for problem in answers[case.id]["problems"]]
        verdict = Verdict(problems, answers[case.id]["failure"])
        results[case.id] = to_result(case.rule, verdict, case.document, potential)
    return results


def table(rows: list[list[str]]) -> None:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    for number, row in enumerate(rows):
        print("| " + " | ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)) + " |")
        if number == 0:
            print("|" + "|".join("-" * (w + 2) for w in widths) + "|")


def share(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else "-"


def headline(runs: dict[str, dict], scores: dict[str, Scored], cases: list[Case]) -> None:
    by_id = {case.id: case for case in cases}
    texts = {(case.id, b.id): b.text for case in cases for b in case.document.blocks}
    unreachable = {
        (case.id, block)
        for case in cases
        if case.flagged is not None
        for block in case.places("violation") - {MISSING} - set(case.flagged)
    }
    rows = [["", *(f"{name}, from {cut}" for name in runs for cut in POTENTIAL_CUTOFFS)]]
    lines: dict[str, list[str]] = {}

    def add(name: str, value: str) -> None:
        lines.setdefault(name, []).append(value)

    for name, run in runs.items():
        s = scores[name]
        total = len(s.violations)
        for cut in POTENTIAL_CUTOFFS:
            found, wrong = s.found(cut), s.wrong(cut)
            results = outcomes(run["checks"], cases, cut)
            broken = [c for c in cases if c.expected == "violated"]
            clean = [c for c in cases if c.expected == "passed"]
            add("Violations shown", share(len(found), total))
            add("  at least, by chance", f"{lower_bound(len(found), total):.0%}")
            add("  as a problem (75+)", share(len(s.found(PROBLEM_FROM)), total))
            for route in ("whole", "candidates"):
                places = {p for p in s.violations if by_id[p[0]].route == route}
                add(f"  in documents sent as {route}", share(len(found & places), len(places)))
            missing = {p for p in s.violations if p[1] == MISSING}
            add("  missing content", share(len(found & missing), len(missing)))
            add("Lost: never reported", str(sum(c is None for c in s.violations.values())))
            add(
                "Lost: confidence too low",
                str(sum(c is not None and c < cut for c in s.violations.values())),
            )
            add("False alarms shown", str(len(wrong)))
            add("  as a problem (75+)  ", str(len(s.wrong(PROBLEM_FROM))))
            alike = {(c.id, b) for c in cases for b in c.places("allowed") - c.places("violation")}
            add("  on labelled look-alikes", share(len(wrong & alike), len(alike)))
            add("Shown items that are real", share(len(found), len(found) + len(wrong)))
            add(
                "Broken rules shown as passed",
                share(sum(results[c.id].outcome == "passed" for c in broken), len(broken)),
            )
            add(
                "Clean rules shown as violated",
                share(sum(results[c.id].outcome == "violated" for c in clean), len(clean)),
            )
            add(
                "Clean rules shown as passed",
                share(sum(results[c.id].outcome == "passed" for c in clean), len(clean)),
            )
            quotes = [
                (ch["case"], p) for ch in run["checks"] for p in ch["problems"] if p["block_id"]
            ]
            bad = sum(
                not contains_quote(texts.get((i, p["block_id"]), ""), p["quote"]) for i, p in quotes
            )
            add("Quotes not word for word", share(bad, len(quotes)))
            add("Checks that failed", str(sum(ch["failure"] is not None for ch in run["checks"])))
            add("Cost", f"${run['cost']:.2f}")
            add("Seconds per check, median", f"{median(ch['seconds'] for ch in run['checks']):.0f}")
    table(rows + [[name, *values] for name, values in lines.items()])
    print(f"\nThe first pass did not flag {len(unreachable)} violation(s): {sorted(unreachable)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mistakes", action="store_true", help="list what each model got wrong")
    parser.add_argument(
        "--unlabelled",
        action="store_true",
        help="list reported blocks without a label, without saying which model reported them",
    )
    args = parser.parse_args()

    cases = load_cases()
    runs = {p.stem: json.loads(p.read_text("utf-8")) for p in sorted(RESULTS_DIR.glob("*.json"))}
    if not runs:
        raise SystemExit(
            "No results yet. Start with: uv run python -m evals.verdict.run --estimate"
        )
    scores = {name: score(run["checks"], cases) for name, run in runs.items()}
    headline(runs, scores, cases)

    print("\nIs the gap in violations shown more than chance? (below 5% = clear)\n")
    names = list(runs)
    rows = [["", "Cutoff", "Only first", "Only second", "Chance"]]
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            for cut in POTENTIAL_CUTOFFS:
                first, second = scores[a].found(cut), scores[b].found(cut)
                only = len(first - second), len(second - first)
                rows.append([f"{a} / {b}", str(cut), *map(str, only), f"{sign_test(*only):.1%}"])
    table(rows)

    print("\nEvery cutoff: violations shown, false alarms shown\n")
    rows = [["From", *names]]
    for cut in SWEEP:
        cells = [f"{len(s.found(cut))}, {len(s.wrong(cut))}" for s in scores.values()]
        rows.append([str(cut), *cells])
    table(rows)

    texts = {(c.id, b.id): b.text[:300] for c in cases for b in c.document.blocks}
    rules = {case.id: case.rule.text for case in cases}
    if args.mistakes:
        for name, s in scores.items():
            reasons = {
                (check["case"], p["block_id"] or MISSING): p["explanation"]
                for check in runs[name]["checks"]
                for p in check["problems"]
            }
            lost = s.violations.keys() - s.found(max(POTENTIAL_CUTOFFS))
            wrong = s.wrong(min(POTENTIAL_CUTOFFS))
            for title, places in (("LOST", lost), ("FALSE", wrong)):
                for place in sorted(places):
                    confidence = s.violations.get(place, s.false_alarms.get(place))
                    print(f"\n{name} {title} at {confidence} {place} [{rules[place[0]]}]")
                    print(f"  text:  {texts.get(place, '')!r}")
                    print(f"  model: {reasons.get(place, 'not reported')}")
    if args.unlabelled:
        allowed = {(c.id, b) for c in cases for b in c.places("allowed") | c.places("satisfied")}
        pooled = {p for s in scores.values() for p in s.wrong(min(POTENTIAL_CUTOFFS))} - allowed
        print(f"\n{len(pooled)} reported places without a label")
        for place in sorted(pooled):
            print(f"{place} [{rules[place[0]]}]\n   {texts.get(place, '')!r}")


if __name__ == "__main__":
    main()
