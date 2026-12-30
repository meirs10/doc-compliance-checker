"""Runs one check: extract the document, judge it, save the result."""

import logging

from app import documents, judging, rules
from app.config import Settings
from app.contracts import CheckRun, ComponentName, Judgment, ParsedDocument, RuleResult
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
            storage.source_path(run.id), images_dir, run.id, run.filename, run.rules, llm
        )
        storage.save(run.id, document)

        run.status = "judging"
        storage.save(run.id, run)
        judgment = await judging.judge_document(
            document, run.rules, images_dir, llm, settings, on_progress
        )
        run.judgment = _complete(judgment, run, document)
        run.status = "done"
    except Exception as exc:
        log.exception("Run %s failed", run.id)
        run.status = "failed"
        run.error = str(exc) or type(exc).__name__
    storage.save(run.id, run)


def _complete(judgment: Judgment, run: CheckRun, document: ParsedDocument) -> Judgment:
    """A rule the judge left out must show as not checked, not vanish. And no
    rule can pass while the document has a picture that nobody could read."""
    unread = sum(image.reading.status == "not_checked" for image in document.images)
    unread_reason = f"{unread} picture(s) in the document could not be read." if unread else None
    by_rule = {result.rule_id: result for result in judgment.results}
    results = []
    for rule in run.rules:
        result = by_rule.get(rule.id)
        findings = result.findings if result else []
        reason = result.not_checked_reason if result else "The judging step returned no result."
        results.append(RuleResult.from_findings(rule.id, findings, reason or unread_reason))
    return judgment.model_copy(update={"results": results})
