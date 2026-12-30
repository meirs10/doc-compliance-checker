"""Runs the app's first pass with every setup and saves which blocks it flagged.

Calls the real LLMs. Setups that already have a result are skipped, so a run
that stopped can be continued.

Run: uv run python -m evals.scan.run [--budget 5] [--only haiku] [--smoke]
"""

import argparse
import asyncio
import json
import logging
import time
from pathlib import Path

from app.config import Settings
from app.contracts import Block, ParsedDocument, Rule, RuleGuide
from app.judging import triage
from app.judging.chunks import split_into_chunks
from app.llm import LLMClient
from evals.scan.cases import SETUPS, Case, Setup, load_cases

RESULTS_DIR = Path(__file__).parent / "results"
CONCURRENCY = 16

MAX_TOKENS = 16_000
"""More room than the app gives, so that no model loses a chunk only because it
thinks longer. The longest answer is saved, to choose the app's limit from."""


class OverBudget(Exception):
    pass


class Usage(logging.Handler):
    """Adds up what OpenRouter reports and LLMClient logs for each call."""

    def __init__(self, budget: float) -> None:
        super().__init__()
        self.budget = budget
        self.cost = 0.0
        self.calls = 0
        self.longest = 0

    def emit(self, record: logging.LogRecord) -> None:
        usage = record.args[1] if isinstance(record.args, tuple) and len(record.args) == 2 else None
        if isinstance(usage, dict):
            self.calls += 1
            self.cost += usage.get("cost") or 0
            self.longest = max(self.longest, usage.get("completion_tokens") or 0)


class BudgetedClient(LLMClient):
    """Refuses to start a call once the budget is spent. Not an LLMError, so the
    scan cannot take it for a chunk that failed."""

    def __init__(self, settings: Settings, usage: Usage) -> None:
        super().__init__(settings)
        self.usage = usage

    async def _send(self, request):
        if self.usage.cost >= self.usage.budget:
            raise OverBudget(f"stopped at ${self.usage.cost:.2f}")
        return await super()._send(request)


async def run_setup(setup: Setup, cases: list[Case], usage: Usage) -> dict:
    settings = Settings().model_copy(
        update={"small_model": setup.model, "llm_max_concurrency": CONCURRENCY}
    )
    llm = BudgetedClient(settings, usage)
    cost, calls, usage.longest, start = usage.cost, usage.calls, 0, time.perf_counter()

    async def scan(case: Case, chunks: list[list[Block]], rule: Rule) -> dict:
        found = await triage.find_candidates(case.document, chunks, rule, llm, lambda: None)
        return {
            "document": case.document.id,
            "rule": rule.id,
            "flagged": [i for passage in found.passages for i in passage.candidate_ids],
            "unscanned": [[block.id for block in chunk] for chunk in found.unscanned],
        }

    jobs = []
    for case in cases:
        chunks = split_into_chunks(case.document.blocks, limit=setup.chunk_tokens)
        jobs += [scan(case, chunks, rule) for rule in case.rules]
    checks = await asyncio.gather(*jobs)
    return {
        "model": setup.model,
        "chunk_tokens": setup.chunk_tokens,
        "cost": usage.cost - cost,
        "calls": usage.calls - calls,
        "seconds": time.perf_counter() - start,
        "longest_answer": usage.longest,
        "checks": checks,
    }


def smoke_case() -> Case:
    """A tiny made-up document, to see that every model answers at all."""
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
    return Case(ParsedDocument(id="d", filename="d", blocks=blocks, token_count=30), [rule], [])


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=float, default=5.0, help="US dollars for this run")
    parser.add_argument("--only", default="", help="run setups whose name contains this")
    parser.add_argument("--smoke", action="store_true", help="one tiny call per model, not saved")
    args = parser.parse_args()

    triage.SCAN_MAX_TOKENS = MAX_TOKENS
    usage = Usage(args.budget)
    logger = logging.getLogger("app.llm")
    logger.setLevel(logging.INFO)
    logger.addHandler(usage)

    cases = [smoke_case()] if args.smoke else load_cases()
    RESULTS_DIR.mkdir(exist_ok=True)
    for setup in SETUPS[::2] if args.smoke else SETUPS:
        path = RESULTS_DIR / f"{setup.name}.json"
        if args.only not in setup.name:
            continue
        if path.exists() and not args.smoke:
            print(f"{setup.name}: already done")
            continue
        try:
            result = await run_setup(setup, cases, usage)
        except OverBudget as exc:
            raise SystemExit(f"{setup.name}: {exc}, not saved") from exc
        failed = sum(len(check["unscanned"]) for check in result["checks"])
        print(
            f"{setup.name}: {result['calls']} calls, {failed} chunks failed, "
            f"${result['cost']:.4f}, {result['seconds']:.0f}s"
        )
        if args.smoke:
            print("  flagged", result["checks"][0]["flagged"])
        else:
            path.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
