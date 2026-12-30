"""Component 3: judging logic.

PLACEHOLDER. Brief: docs/sessions/3-judging.md
"""

from collections.abc import Callable
from pathlib import Path

from app.config import Settings
from app.contracts import Finding, Judgment, ParsedDocument, Rule, RuleResult
from app.llm import LLMClient

IS_PLACEHOLDER = True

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
    results = []
    for number, rule in enumerate(rules):
        block = document.blocks[-1]
        finding = Finding(
            rule_id=rule.id,
            kind="quote",
            status="confirmed" if number % 3 == 0 else "needs_review",
            explanation="[SAMPLE] No judging took place. This shows how a finding looks.",
            block_id=block.id,
            quote=block.text,
        )
        if number % 3 == 2:
            result = RuleResult.from_findings(rule.id, [], "[SAMPLE] The model declined to answer.")
        else:
            result = RuleResult.from_findings(rule.id, [finding])
        results.append(result)
        on_progress(number + 1, len(rules))
    return Judgment(path="direct", results=results)
