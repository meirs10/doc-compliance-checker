"""Runs one check: extract the document, judge it, save the result."""

import logging

from app import documents, judging, rules
from app.config import Settings
from app.contracts import CheckRun, ComponentName, Judgment, RuleResult
from app.llm import LLMClient
from app.storage import Storage

log = logging.getLogger(__name__)

COMPONENTS = {"rules": rules, "documents": documents, "judging": judging}


def placeholder_components() -> list[ComponentName]:
    return [name for name, component in COMPONENTS.items() if component.IS_PLACEHOLDER]


async def execute_run(run: CheckRun, storage: Storage, llm: LLMClient, settings: Settings) -> None:
    def on_progress(done: int, total: int) -> None:
        run.steps_done, run.steps_total = done, total
        storage.save(run.id, run)

    try:
        run.status = "extracting"
        storage.save(run.id, run)
        images_dir = storage.images_dir(run.id)
        document = await documents.extract_document(
            storage.source_path(run.id), images_dir, run.id, run.filename, llm
        )
        storage.save(run.id, document)

        run.status = "judging"
        storage.save(run.id, run)
        judgment = await judging.judge_document(
            document, run.rules, images_dir, llm, settings, on_progress
        )
        run.judgment = _with_every_rule(judgment, run)
        run.status = "done"
    except Exception as exc:
        log.exception("Run %s failed", run.id)
        run.status = "failed"
        run.error = str(exc) or type(exc).__name__
    storage.save(run.id, run)


def _with_every_rule(judgment: Judgment, run: CheckRun) -> Judgment:
    """A rule the judge left out must show as not checked, not vanish."""
    by_rule = {result.rule_id: result for result in judgment.results}
    results = [
        by_rule.get(rule.id)
        or RuleResult.from_findings(rule.id, [], "The judging step returned no result.")
        for rule in run.rules
    ]
    return judgment.model_copy(update={"results": results})
