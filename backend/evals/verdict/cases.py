"""The seven labelled documents, each with the input the smart LLM gets in the app."""

import json
from dataclasses import dataclass
from pathlib import Path

from app.contracts import Block, ParsedDocument, Rule, RuleGuide
from app.judging.triage import RuleCandidates, group_into_passages
from app.judging.verdict import Reading, read_candidates, read_whole

DOCUMENTS_DIR = Path(__file__).parent / "documents"
FIRST_PASS = Path(__file__).parents[1] / "scan" / "results" / "gpt-6-luna_12k.json"

DIRECT_LIMIT = 15_000
"""Documents up to this size are read whole, larger ones as flagged passages."""

MISSING = "missing"
"""Stands for "required content is not there". Scored like a block."""


@dataclass(frozen=True)
class Case:
    """One rule checked against one document."""

    document: ParsedDocument
    rule: Rule
    expected: str
    labels: list[dict]
    flagged: list[str] | None
    """What the first pass flagged. None if the document is read whole."""

    @property
    def id(self) -> str:
        return f"{self.document.id}/{self.rule.id}"

    @property
    def route(self) -> str:
        return "whole" if self.flagged is None else "candidates"

    def places(self, verdict: str) -> set[str]:
        """Blocks with this label. A block counts once, however many labels it has."""
        return {
            MISSING if label.get("missing") else label["block"]
            for label in self.labels
            if label["verdict"] == verdict
        }

    def reading(self) -> Reading:
        """Built by the app's own code."""
        if self.flagged is None:
            return read_whole(self.document)
        passages = group_into_passages(self.document.blocks, set(self.flagged))
        return read_candidates(self.document, RuleCandidates(self.rule, passages, unscanned=[]))


def load_cases() -> list[Case]:
    first_pass = json.loads(FIRST_PASS.read_text(encoding="utf-8"))["checks"]
    flagged = {(check["document"], check["rule"]): check["flagged"] for check in first_pass}
    cases = []
    for path in sorted(DOCUMENTS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        name, size = data["name"], data["token_count"]
        blocks = [Block(**block) for block in data["blocks"]]
        document = ParsedDocument(id=name, filename=name, blocks=blocks, token_count=size)
        for rule in data["rules"]:
            cases.append(
                Case(
                    document=document,
                    rule=Rule(
                        id=rule["id"],
                        text=rule["text"],
                        guide=RuleGuide(**rule["guide"]),
                        approved=True,
                    ),
                    expected=rule["expected"],
                    labels=[label for label in data["labels"] if label["rule"] == rule["id"]],
                    flagged=None if size <= DIRECT_LIMIT else flagged[name, rule["id"]],
                )
            )
    return cases
