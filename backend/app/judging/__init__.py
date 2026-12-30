"""Component 3: judging logic. Brief: docs/sessions/3-judging.md

Small documents go to the smart LLM whole. In large ones the small LLM first
flags passages (triage.py). Either way the smart LLM decides (verdict.py).
"""

import asyncio
from collections.abc import Callable
from pathlib import Path

from app.config import Settings
from app.contracts import Judgment, ParsedDocument, Rule, RuleResult
from app.judging.chunks import split_into_chunks
from app.judging.triage import find_candidates
from app.judging.verdict import judge_rule, read_candidates, read_whole, to_result
from app.llm import LLMClient

IS_PLACEHOLDER = False

OnProgress = Callable[[int, int], None]
"""Called with (steps done, steps in total)."""


async def judge_document(
    document: ParsedDocument,
    rules: list[Rule],
    images_dir: Path,
    llm: LLMClient,
    settings: Settings,
    on_progress: OnProgress,
) -> Judgment:
    """Check the document against approved rules and return one result per rule."""
    is_direct = document.token_count <= settings.direct_path_max_tokens
    chunks = [] if is_direct else split_into_chunks(document.blocks)
    steps_done = 0
    candidate_count = 0

    def step() -> None:
        nonlocal steps_done
        steps_done += 1
        on_progress(steps_done, len(rules) * (len(chunks) + 1))

    async def check(rule: Rule) -> RuleResult:
        nonlocal candidate_count
        if is_direct:
            reading = read_whole(document)
        else:
            found = await find_candidates(document, chunks, rule, llm, step)
            candidate_count += sum(len(passage.candidate_ids) for passage in found.passages)
            reading = read_candidates(document, found)
        verdict = await judge_rule(rule, reading, llm)
        step()
        return to_result(rule, verdict, document)

    # The first rule runs alone on the direct path, because the cached document
    # can be reused only once the first answer has started.
    alone = 1 if is_direct else 0
    results = [await check(rule) for rule in rules[:alone]]
    results += await asyncio.gather(*(check(rule) for rule in rules[alone:]))
    return Judgment(
        path="direct" if is_direct else "chunked",
        results=results,
        candidate_count=None if is_direct else candidate_count,
    )
