"""Rewrites every rule in rules.md with each model and both options, and saves the results.

Run: uv run python -m evals.rules.run
"""

import asyncio
import json
import logging
import re
import time
from collections import Counter
from contextvars import ContextVar
from pathlib import Path

from app.config import Settings
from app.llm import LLMClient, LLMError
from evals.rules.refine import all_in_one, one_by_one

HERE = Path(__file__).parent
OPTIONS = {"all_in_one": all_in_one, "one_by_one": one_by_one}
MODELS = [
    "z-ai/glm-5.3-flash",
    "openai/gpt-6-luna",
    "anthropic/claude-haiku-5.5",
    "anthropic/claude-sonnet-5.6",
]

costs: Counter[tuple[str, str]] = Counter()
current_run: ContextVar[tuple[str, str]] = ContextVar("current_run")
"""The model and option that the current asyncio task works for."""


class CostLog(logging.Handler):
    """Adds up the cost that OpenRouter reports and LLMClient logs for each call."""

    def emit(self, record: logging.LogRecord) -> None:
        if isinstance(record.args, tuple) and isinstance(record.args[-1], dict):
            costs[current_run.get()] += record.args[-1].get("cost") or 0


def load_people(text: str) -> dict[str, list[str]]:
    """The rules of each person, by heading."""
    people: dict[str, list[str]] = {}
    for line in text.splitlines():
        if line.startswith("## "):
            rules = people.setdefault(line[3:], [])
        elif line.startswith("- "):
            rules.append(line[2:])
    return people


def lost_numbers(rule: str, refined: str) -> list[str]:
    """Numbers in the rule that the rewrite no longer has."""
    return sorted(set(re.findall(r"\d+", rule)) - set(re.findall(r"\d+", refined)))


async def rewrite(model: str, option: str, rules: list[str]) -> dict:
    """The rewrites for one person, and how long that person would have waited."""
    current_run.set((model, option))
    llm = LLMClient(Settings(rules_model=model))
    start = time.perf_counter()
    try:
        refined, error = await OPTIONS[option](rules, llm), None
    except LLMError as exc:
        refined, error = None, f"{type(exc).__name__}: {exc}"
    return {"refined": refined, "error": error, "seconds": round(time.perf_counter() - start, 1)}


async def main() -> None:
    logger = logging.getLogger("app.llm")
    logger.setLevel(logging.INFO)
    logger.addHandler(CostLog())
    people = load_people((HERE / "rules.md").read_text(encoding="utf-8"))
    results: dict[str, dict] = {model: {} for model in MODELS}
    for option in OPTIONS:
        jobs = [(model, person) for model in MODELS for person in people]
        done = await asyncio.gather(*(rewrite(m, option, people[p]) for m, p in jobs))
        for model in MODELS:
            answers = {p: r for (m, p), r in zip(jobs, done, strict=True) if m == model}
            cost = round(costs[model, option], 5)
            results[model][option] = {"cost": cost, "people": answers}
            failed = [f"{p}: {a['error']}" for p, a in answers.items() if a["error"]]
            print(f"{model} {option}: ${cost}, failed: {failed}")
        text = json.dumps({"people": people, "results": results}, indent=1, ensure_ascii=False)
        (HERE / "results.json").write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    asyncio.run(main())
