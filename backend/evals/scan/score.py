"""Compares the saved results with the labels. Free: it calls no LLM.

Run: uv run python -m evals.scan.score [--misses]
"""

import argparse
import json
from dataclasses import dataclass

from evals.scan.cases import Case, load_cases
from evals.scan.run import RESULTS_DIR

TIE = 3
"""Differences of up to this many violations are a tie: repeats of one setup
differed by that much in an earlier trial."""

Place = tuple[str, str, str]
"""Document, rule and block. A block counts once per rule, however many labels it has."""


@dataclass(frozen=True)
class Labels:
    violations: dict[Place, dict]
    look_alikes: set[Place]
    satisfied: set[Place]


@dataclass(frozen=True)
class Score:
    missed: set[Place]
    flagged_share: float
    """How much the smart LLM would have to judge: flagged blocks of all blocks."""
    look_alikes: int
    satisfied: int
    failed_chunks: int


def read_labels(cases: list[Case]) -> Labels:
    """Content that is missing altogether has no block to flag, so it is left out."""
    places: dict[str, dict[Place, dict]] = {"violation": {}, "allowed": {}, "satisfied": {}}
    for case in cases:
        for label in case.labels:
            if label["verdict"] in places and not label.get("missing"):
                place = (case.document.id, label["rule"], label["block"])
                places[label["verdict"]].setdefault(place, label)
    violations = places["violation"]
    return Labels(
        violations=violations,
        look_alikes=places["allowed"].keys() - violations.keys(),
        satisfied=set(places["satisfied"]),
    )


def score(checks: list[dict], labels: Labels, cases: list[Case]) -> Score:
    """A chunk that failed counts as not flagged. In the app the smart LLM would
    read it, but here that would hide a small model that often fails."""
    flagged = {(c["document"], c["rule"], block_id) for c in checks for block_id in c["flagged"]}
    total = sum(len(case.document.blocks) * len(case.rules) for case in cases)
    return Score(
        missed=labels.violations.keys() - flagged,
        flagged_share=len(flagged) / total,
        look_alikes=len(labels.look_alikes & flagged),
        satisfied=len(labels.satisfied & flagged),
        failed_chunks=sum(len(check["unscanned"]) for check in checks),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--misses", action="store_true", help="list every missed violation")
    args = parser.parse_args()

    cases = load_cases()
    labels = read_labels(cases)
    count = len(labels.violations)
    rows = []
    for path in sorted(RESULTS_DIR.glob("*.json")):
        result = json.loads(path.read_text(encoding="utf-8"))
        rows.append((path.stem, result, score(result["checks"], labels, cases)))
    if not rows:
        raise SystemExit("No results yet. Start with: uv run python -m evals.scan.run")
    # The rule for choosing, set before the first run: violations found, then
    # fewer flagged blocks among setups that tie, then cost.
    fewest = min(len(s.missed) for _, _, s in rows)
    rows.sort(
        key=lambda r: (
            max(0, len(r[2].missed) - fewest - TIE),
            r[2].flagged_share,
            r[1]["cost"],
        )
    )

    print(f"{'Setup (best first)':26} {'found':>13} {'flagged':>8} {'look-alikes':>12} "
          f"{'must-have':>9} {'failed':>6} {'cost':>7} {'time':>6} {'longest':>8}")  # fmt: skip
    for name, result, s in rows:
        found = count - len(s.missed)
        print(
            f"{name:26} {found:3}/{count} {found / count:5.1%} {s.flagged_share:8.1%} "
            f"{s.look_alikes:6}/{len(labels.look_alikes):<5} "
            f"{s.satisfied:4}/{len(labels.satisfied):<4} {s.failed_chunks:6} "
            f"{result['cost']:6.2f}$ {result['seconds']:5.0f}s {result['longest_answer']:8}"
        )

    groups = {
        "in text": lambda place, label: "picture" not in label,
        "in pictures": lambda place, label: "picture" in label,
        "planted": lambda place, label: label["origin"] == "planted",
        "original": lambda place, label: label["origin"] == "original",
        **{case.document.id: lambda p, _, d=case.document.id: p[0] == d for case in cases},
    }
    print("\nViolations found, by group")
    for group, belongs in groups.items():
        members = {p for p, label in labels.violations.items() if belongs(p, label)}
        found = "  ".join(f"{name} {len(members - s.missed)}" for name, _, s in rows)
        print(f"{group:32} of {len(members):3}: {found}")

    if args.misses:
        for name, _, s in rows:
            print(f"\n{name} missed")
            for place in sorted(s.missed):
                print(f"  {' '.join(place)}: {labels.violations[place]['quote']!r}")


if __name__ == "__main__":
    main()
