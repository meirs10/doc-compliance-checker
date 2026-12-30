# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pydantic"]
# ///
"""Verifies the agent's answers and writes the report. Calls no model.

The agent judges, but code decides the outcome. A rule passes only if there is
an answer for every part of the document and every picture was looked at.
"""

import argparse
import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.contracts import (
    Block,
    Finding,
    FindingStatus,
    ImageAsset,
    Judgment,
    ParsedDocument,
    RuleResult,
)
from parts import split_into_parts

PROBLEM_FROM = 75
POTENTIAL_FROM = 10
"""Confidence from which a finding is a problem or a potential problem. The app
uses 40 for the second, measured for its own model. Here any agent can be the
judge, so the cutoff stays low and hides less. SKILL.md does not mention the
numbers: a model that knows a cutoff aims for it."""

WHOLE = "whole"
"""Name of the answer about the document as a whole, given after the last part."""

OUTCOMES = {
    "violated": "Violated",
    "needs_review": "Needs review",
    "passed": "Passed",
    "not_checked": "Not fully checked",
}
STATUSES = {
    "confirmed": "Problem",
    "needs_review": "Potential problem",
    "dismissed": "Not a problem",
}


# --- What the agent writes ---------------------------------------------------


class Strict(BaseModel):
    # A misspelled field must be an error, not a finding that quietly disappears.
    model_config = ConfigDict(extra="forbid")


class CheckedRule(Strict):
    id: str
    text: str
    meaning: str


class RuleList(Strict):
    rules: list[CheckedRule]


class Problem(Strict):
    """One possible violation. Without a block and a quote, something is missing."""

    block_id: str | None
    quote: str | None
    explanation: str
    confidence: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def has_both_or_neither(self) -> "Problem":
        if bool(self.block_id) != bool(self.quote):
            raise ValueError("block_id and quote go together")
        return self


class Answer(Strict):
    """What the agent found in one part. Each rule needs an entry, even an empty one."""

    pictures_viewed: list[str] = []
    findings: dict[str, list[Problem]]


# --- Verification ------------------------------------------------------------


def verify(
    document: ParsedDocument, rules: list[CheckedRule], answers_dir: Path
) -> tuple[Judgment, list[str]]:
    """One result per rule, and a list of what the agent still has to fix."""
    chunks = split_into_parts(document.blocks)
    parts = {f"part-{number:02}": blocks for number, blocks in enumerate(chunks, 1)}
    answers, to_fix = _read_answers([*parts, WHOLE], answers_dir)

    viewed = {image_id for answer in answers.values() for image_id in answer.pictures_viewed}
    unseen = [
        image for image in document.images if not (_is_viewable(image) and image.id in viewed)
    ]
    for image in filter(_is_viewable, unseen):
        part = next(n for n, blocks in parts.items() if image.id in {b.image_id for b in blocks})
        to_fix.append(f"{part}: look at images/{image.filename}, then list {image.id}.")

    known = {rule.id for rule in rules}
    for name, answer in answers.items():
        to_fix += [f"{name}: there is no rule {i}." for i in sorted(answer.findings.keys() - known)]

    blocks = {block.id: block for block in document.blocks}
    results = []
    for rule in rules:
        reasons = []
        unanswered = [
            name
            for name in [*parts, WHOLE]
            if name not in answers or rule.id not in answers[name].findings
        ]
        if unanswered:
            reasons.append(f"No answer for: {', '.join(unanswered)}.")
            to_fix += [f"{n}: no entry for rule {rule.id}." for n in unanswered if n in answers]
        if unseen:
            reasons.append(f"Pictures not checked: {', '.join(image.id for image in unseen)}.")

        # Parts overlap, so the same quote can be reported twice. Keep the surest.
        surest: dict[tuple[str | None, str], Problem] = {}
        for name, answer in answers.items():
            for problem in answer.findings.get(rule.id, []):
                if fix := _what_is_wrong(problem, name, blocks):
                    to_fix.append(f"{name}, rule {rule.id}: {fix}")
                key = (problem.block_id, _normalize(problem.quote or problem.explanation))
                if key not in surest or problem.confidence > surest[key].confidence:
                    surest[key] = problem
        problems = sorted(surest.values(), key=lambda problem: -problem.confidence)
        findings = [_to_finding(rule.id, problem, blocks) for problem in problems]
        results.append(RuleResult.from_findings(rule.id, findings, " ".join(reasons) or None))
    return Judgment(path="chunked" if len(parts) > 1 else "direct", results=results), to_fix


def _read_answers(names: list[str], answers_dir: Path) -> tuple[dict[str, Answer], list[str]]:
    answers: dict[str, Answer] = {}
    to_fix: list[str] = []
    for name in names:
        try:
            text = (answers_dir / f"{name}.json").read_text(encoding="utf-8-sig")
            answers[name] = Answer.model_validate_json(text)
        except FileNotFoundError:
            to_fix.append(f"{name}: answers/{name}.json does not exist.")
        except ValueError as exc:  # Not UTF-8, not JSON or not the right fields.
            to_fix.append(f"{name}: answers/{name}.json is not valid. {exc}")
    return answers, to_fix


def _is_viewable(image: ImageAsset) -> bool:
    return image.media_type.startswith("image/")


def _what_is_wrong(problem: Problem, name: str, blocks: dict[str, Block]) -> str | None:
    if problem.block_id is None:
        if name == WHOLE:
            return None
        return f"one part cannot show that something is missing. Report it in {WHOLE}.json."
    block = blocks.get(problem.block_id)
    if block is None:
        return f"there is no block {problem.block_id}."
    # OCR can misread, so a quote from a picture does not have to match.
    if block.image_id or contains_quote(block.text, problem.quote):
        return None
    return f'"{problem.quote}" is not in block {block.id}. Copy the words exactly.'


def _to_finding(rule_id: str, problem: Problem, blocks: dict[str, Block]) -> Finding:
    status: FindingStatus = "dismissed"
    if problem.confidence >= PROBLEM_FROM:
        status = "confirmed"
    elif problem.confidence >= POTENTIAL_FROM:
        status = "needs_review"
    explanation = problem.explanation
    block = blocks.get(problem.block_id)
    if problem.block_id and not (block and contains_quote(block.text, problem.quote)):
        # Our own check must not hide a real violation, so it is never dropped.
        status = "needs_review" if status == "confirmed" else status
        source = "by OCR in the picture" if block and block.image_id else "in the document"
        explanation += f" (This quote was not found word for word {source}.)"
    return Finding(
        rule_id=rule_id,
        kind="quote" if problem.block_id else "missing",
        status=status,
        explanation=explanation,
        block_id=problem.block_id,
        quote=problem.quote,
    )


def contains_quote(text: str, quote: str) -> bool:
    return _normalize(quote) in _normalize(text)


_SAME_CHARACTER = str.maketrans(
    {**dict.fromkeys("‘’‚′", "'"), **dict.fromkeys("“”„″", '"'), **dict.fromkeys("‐‑‒–—−", "-")}
)


def _normalize(text: str) -> str:
    """Ignore differences in spacing, quotation marks and dashes."""
    return " ".join(text.translate(_SAME_CHARACTER).split())


# --- Report ------------------------------------------------------------------


def write_report(document: ParsedDocument, rules: list[CheckedRule], judgment: Judgment) -> str:
    blocks = {block.id: block for block in document.blocks}
    lines = [
        f"# Compliance check: {_line(document.filename)}",
        "",
        "An AI agent judged this document. Code looked up the quotes and made sure that every "
        "part has an answer.",
        "",
        "| Rule | Result | Problems | Potential problems |",
        "|---|---|---|---|",
    ]
    for rule, result in zip(rules, judgment.results, strict=True):
        rule_text = _line(rule.text).replace("|", "\\|")
        problems, potential = _count(result)
        lines.append(f"| {rule_text} | {OUTCOMES[result.outcome]} | {problems} | {potential} |")
    if document.warnings:
        lines += ["", "## Not everything could be read", ""]
        for warning in document.warnings:
            place = (
                f" (in {_line(' > '.join(warning.section_path))})" if warning.section_path else ""
            )
            lines.append(f"- {_line(warning.message)}{place}")
    for rule, result in zip(rules, judgment.results, strict=True):
        lines += _rule_section(rule, result, blocks)
    return "\n".join(lines) + "\n"


def _count(result: RuleResult) -> tuple[int, int]:
    """How many problems and potential problems a rule has."""
    statuses = [finding.status for finding in result.findings]
    return statuses.count("confirmed"), statuses.count("needs_review")


def _rule_section(rule: CheckedRule, result: RuleResult, blocks: dict[str, Block]) -> list[str]:
    lines = ["", f"## {_line(rule.text)}", "", f"**{OUTCOMES[result.outcome]}**"]
    if result.not_checked_reason:
        lines += ["", f"The check is incomplete. {_line(result.not_checked_reason)}"]
    lines += ["", f"Applied as: {_line(rule.meaning)}"]
    for finding in result.findings:
        lines += ["", f"### {STATUSES[finding.status]}: {_place(finding, blocks)}", ""]
        if finding.quote:
            lines += [f"> {_line(finding.quote)}", ""]
        lines.append(_line(finding.explanation))
    return lines


def _place(finding: Finding, blocks: dict[str, Block]) -> str:
    if finding.block_id is None:
        return "missing from the document"
    block = blocks.get(finding.block_id)
    if block is None:
        return "unknown place"
    section = _line(" > ".join(block.section_path)) or "before the first heading"
    return f"{section} ({block.kind.replace('_', ' ')}, {block.id})"


def _line(text: str) -> str:
    """One line, so that text from the document cannot break the layout."""
    return " ".join(text.split()).replace("<", "&lt;")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("folder", type=Path)
    folder: Path = arguments.parse_args().folder

    text = (folder / "document.json").read_text(encoding="utf-8")
    document = ParsedDocument.model_validate_json(text)
    try:
        text = (folder / "rules.json").read_text(encoding="utf-8-sig")
        rules = RuleList.model_validate_json(text).rules
    except (FileNotFoundError, ValidationError) as exc:
        sys.exit(f"rules.json is missing or not valid. {exc}")
    if not rules or len({rule.id for rule in rules}) < len(rules):
        sys.exit("rules.json needs at least one rule, and every rule needs its own id.")

    judgment, to_fix = verify(document, rules, folder / "answers")
    (folder / "judgment.json").write_text(judgment.model_dump_json(indent=1), encoding="utf-8")
    report = folder / "report.md"
    report.write_text(write_report(document, rules, judgment), encoding="utf-8")

    print(f"Report: {report}")
    for rule, result in zip(rules, judgment.results, strict=True):
        problems, potential = _count(result)
        outcome = OUTCOMES[result.outcome]
        print(f"{rule.id}: {outcome} (problems: {problems}, potential problems: {potential})")
    if to_fix:
        print("\nTo fix, then run this again:")
        print("\n".join(f"- {item}" for item in to_fix))
        sys.exit(1)
    print("Nothing left to fix.")


if __name__ == "__main__":
    main()
