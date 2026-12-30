"""The labelled documents, and the setups that are compared."""

import json
from dataclasses import dataclass
from pathlib import Path

from app.contracts import Block, ParsedDocument, Rule, RuleGuide

DOCUMENTS_DIR = Path(__file__).parent / "documents"


@dataclass(frozen=True)
class Setup:
    model: str
    chunk_tokens: int

    @property
    def name(self) -> str:
        return f"{self.model.split('/')[-1]}_{self.chunk_tokens // 1000}k"


MODELS = ["anthropic/claude-haiku-5.5", "openai/gpt-6-luna", "z-ai/glm-5.3-flash"]
SETUPS = [Setup(model, size) for model in MODELS for size in (6_000, 12_000)]


@dataclass(frozen=True)
class Case:
    document: ParsedDocument
    rules: list[Rule]
    labels: list[dict]


def load_cases() -> list[Case]:
    cases = []
    for path in sorted(DOCUMENTS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        document = ParsedDocument(
            id=data["name"],
            filename=data["name"],
            blocks=[Block(**block) for block in data["blocks"]],
            token_count=data["token_count"],
        )
        rules = [
            Rule(id=rule["id"], text=rule["text"], guide=RuleGuide(**rule["guide"]), approved=True)
            for rule in data["rules"]
        ]
        cases.append(Case(document, rules, data["labels"]))
    return cases
