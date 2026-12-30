"""Asks every model for its verdicts and saves them with their confidence.

No threshold is applied, so `score` can compare thresholds without new calls.
Models that already have a result are skipped.

Run: uv run python -m evals.verdict.run [--estimate | --smoke] [--budget 8] [--only sonnet]
"""

import argparse
import asyncio
import json
import logging
import time
from pathlib import Path

from app.config import Settings
from app.contracts import Block, ParsedDocument, Rule, RuleGuide
from app.judging.verdict import MAX_TOKENS, SYSTEM, _render, judge_rule
from evals.scan.run import BudgetedClient, OverBudget, Usage
from evals.verdict.cases import Case, load_cases
from evals.verdict.variants import VARIANTS, Variant

RESULTS_DIR = Path(__file__).parent / "results"
CONCURRENCY = 8


async def run_variant(variant: Variant, cases: list[Case], usage: Usage) -> dict:
    settings = Settings().model_copy(
        update={"smart_model": variant.model, "llm_max_concurrency": CONCURRENCY}
    )
    llm = BudgetedClient(settings, usage)
    slots = asyncio.Semaphore(CONCURRENCY)
    cost, calls, usage.longest, start = usage.cost, usage.calls, 0, time.perf_counter()

    async def check(case: Case) -> dict:
        async with slots:  # so that waiting for a free slot does not count as thinking time
            began = time.perf_counter()
            verdict = await judge_rule(case.rule, case.reading(), llm, effort=variant.effort)
        return {
            "case": case.id,
            "problems": [problem.model_dump() for problem in verdict.problems],
            "failure": verdict.failure,
            "seconds": time.perf_counter() - began,
        }

    checks = await asyncio.gather(*(check(case) for case in cases))
    return {
        "model": variant.model,
        "effort": variant.effort,
        "cost": usage.cost - cost,
        "calls": usage.calls - calls,
        "seconds": time.perf_counter() - start,
        "longest_answer": usage.longest,
        "checks": checks,
    }


def smoke_case() -> Case:
    """A tiny made-up document, to see that a model answers at all."""
    texts = ["The pump is painted blue.", "It reaches 90 km/h.", "Delivery is in March."]
    blocks = [Block(id=f"b{n}", kind="paragraph", text=text) for n, text in enumerate(texts, 1)]
    guide = RuleGuide(
        interpretation="Do not state how fast, far or strong the product is.",
        scope="passage",
        counts=[],
        does_not_count=[],
        tricky_examples=[],
    )
    rule = Rule(id="r1", text="No performance figures", guide=guide, approved=True)
    document = ParsedDocument(id="d", filename="d", blocks=blocks, token_count=30)
    return Case(document, rule, "violated", [], None)


def input_size(cases: list[Case]) -> dict[str, int]:
    """Characters sent, by route."""
    sizes = {"whole": 0, "candidates": 0}
    for case in cases:
        parts = _render(case.rule, case.reading())
        sizes[case.route] += len(SYSTEM) + sum(len(part.text) for part in parts)
    return sizes


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=float, default=8.0, help="US dollars for this run")
    parser.add_argument("--only", default="", help="run models whose name contains this")
    parser.add_argument("--smoke", action="store_true", help="one tiny call per model, not saved")
    parser.add_argument("--estimate", action="store_true", help="show the size, call nothing")
    args = parser.parse_args()

    if args.estimate:
        cases = load_cases()
        print(f"{len(cases)} checks per model, characters sent: {input_size(cases)}")
        print("flagged blocks to answer:", sum(len(case.flagged or []) for case in cases))
        return

    usage = Usage(args.budget)
    logger = logging.getLogger("app.llm")
    logger.setLevel(logging.INFO)
    logger.addHandler(usage)
    cases = [smoke_case()] if args.smoke else load_cases()
    RESULTS_DIR.mkdir(exist_ok=True)
    for name, variant in VARIANTS.items():
        path = RESULTS_DIR / f"{name}.json"
        if args.only not in name or (path.exists() and not args.smoke):
            continue
        try:
            result = await run_variant(variant, cases, usage)
        except OverBudget as exc:
            raise SystemExit(f"{name}: {exc}, not saved") from exc
        failures = [check["failure"] for check in result["checks"] if check["failure"]]
        print(
            f"{name}: {result['calls']} calls, {len(failures)} failed, ${result['cost']:.4f}, "
            f"{result['seconds']:.0f}s, longest answer {result['longest_answer']}/{MAX_TOKENS}",
            flush=True,
        )
        for failure in sorted(set(failures)):
            print("  ", failure[:200], flush=True)
        if args.smoke:
            print("  ", [(p["block_id"], p["confidence"]) for p in result["checks"][0]["problems"]])
        else:
            text = json.dumps(result, indent=1, ensure_ascii=False)
            path.write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    asyncio.run(main())
