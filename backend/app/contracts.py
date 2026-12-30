"""Data shapes shared by every component.

The rules, documents and judging components only talk to each other through
these models. Changing one affects all three, so agree on it first and then
regenerate the frontend types (see README, "Changing a contract").
"""

from datetime import UTC, datetime
from typing import Literal, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


def new_id() -> str:
    return uuid4().hex[:12]


def now() -> datetime:
    return datetime.now(UTC)


class Contract(BaseModel):
    # Responses always include fields that have defaults, so the generated
    # frontend types should not mark them as optional.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


# --- Rules -------------------------------------------------------------------

RuleScope = Literal["passage", "document"]
"""passage: one passage can break the rule ("no performance figures").
document: only the whole document can ("must include a revision history")."""


class TrickyExample(Contract):
    text: str
    violates: bool
    why: str


class RuleGuide(Contract):
    """How to apply a rule. Drafted by the smart LLM, approved by the user, and
    then given to both the small and the smart LLM."""

    interpretation: str
    scope: RuleScope
    counts: list[str]
    does_not_count: list[str]
    tricky_examples: list[TrickyExample]


class Rule(Contract):
    id: str = Field(default_factory=new_id)
    text: str = Field(min_length=1)
    guide: RuleGuide | None = None
    approved: bool = False
    enabled: bool = True
    created_at: datetime = Field(default_factory=now)

    @model_validator(mode="after")
    def approved_rule_has_guide(self) -> Self:
        if self.approved and self.guide is None:
            raise ValueError("an approved rule needs a guide")
        return self


# --- Documents ---------------------------------------------------------------

BlockKind = Literal[
    "heading",
    "paragraph",
    "list_item",
    "table_row",
    "chart",
    "image",
    "text_box",
    "header",
    "footer",
    "footnote",
    "comment",
]


class Block(Contract):
    """The smallest piece of a document that a finding can point to."""

    id: str
    kind: BlockKind
    text: str
    section_path: list[str] = []
    """Headings above this block, outermost first."""
    image_id: str | None = None
    """Set when the text was read from a picture, so it may contain errors."""


class ImageAsset(Contract):
    id: str
    filename: str
    """File name inside the document's images folder."""
    media_type: str


class ExtractionWarning(Contract):
    """Something in the file that could not be read, so it was not checked."""

    message: str
    section_path: list[str] = []


class ParsedDocument(Contract):
    id: str
    filename: str
    blocks: list[Block]
    images: list[ImageAsset] = []
    warnings: list[ExtractionWarning] = []
    token_count: int
    """Estimated size. Selects the direct or the chunked path."""


# --- Judging -----------------------------------------------------------------

FindingStatus = Literal["confirmed", "needs_review", "dismissed"]
Outcome = Literal["violated", "needs_review", "passed", "not_checked"]
CheckPath = Literal["direct", "chunked"]


class Finding(Contract):
    """One violation. `quote` findings point at text; `missing` findings report
    something the document should contain but does not."""

    id: str = Field(default_factory=new_id)
    rule_id: str
    kind: Literal["quote", "missing"]
    status: FindingStatus
    explanation: str
    block_id: str | None = None
    quote: str | None = None

    @model_validator(mode="after")
    def quote_finding_has_location(self) -> Self:
        if self.kind == "quote" and not (self.block_id and self.quote):
            raise ValueError("a quote finding needs a block_id and a quote")
        return self


class RuleResult(Contract):
    """Build this with `from_findings`, which decides the outcome."""

    rule_id: str
    outcome: Outcome
    findings: list[Finding] = []
    not_checked_reason: str | None = None
    """Set when any part of the check failed, even if violations were found."""

    @classmethod
    def from_findings(
        cls, rule_id: str, findings: list[Finding], not_checked_reason: str | None = None
    ) -> Self:
        statuses = {finding.status for finding in findings}
        if "confirmed" in statuses:
            outcome: Outcome = "violated"
        elif not_checked_reason:
            outcome = "not_checked"
        elif "needs_review" in statuses:
            outcome = "needs_review"
        else:
            outcome = "passed"
        return cls(
            rule_id=rule_id,
            outcome=outcome,
            findings=findings,
            not_checked_reason=not_checked_reason,
        )

    @model_validator(mode="after")
    def passed_means_fully_checked(self) -> Self:
        open_findings = any(finding.status != "dismissed" for finding in self.findings)
        if self.outcome == "passed" and (self.not_checked_reason or open_findings):
            raise ValueError("a rule passes only if it was fully checked with no open findings")
        return self


class Judgment(Contract):
    path: CheckPath
    results: list[RuleResult]
    candidate_count: int | None = None
    """Candidates flagged by the small LLM. None on the direct path."""


# --- Runs --------------------------------------------------------------------

RunStatus = Literal["queued", "extracting", "judging", "done", "failed"]
ComponentName = Literal["rules", "documents", "judging"]


class CheckRun(Contract):
    """One document checked against a snapshot of the approved rules."""

    id: str = Field(default_factory=new_id)
    filename: str
    rules: list[Rule]
    status: RunStatus = "queued"
    steps_done: int = 0
    steps_total: int = 0
    judgment: Judgment | None = None
    error: str | None = None
    placeholders: list[ComponentName] = []
    """Components that returned sample data in this run. Empty for a real run."""
    created_at: datetime = Field(default_factory=now)
