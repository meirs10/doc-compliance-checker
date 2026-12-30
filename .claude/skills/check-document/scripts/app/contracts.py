"""Data shapes shared by every component.

The rules, documents and judging components only talk to each other through
these models. Changing one affects all three, so agree on it first and then
regenerate the frontend types (see README, "Changing a contract").
"""

from datetime import UTC, datetime
from typing import Literal, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator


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
    """Set when the text was read from a picture, so it may contain errors. A
    picture used in several places has one block per place, all with its ID."""


class OcrLine(Contract):
    text: str
    confidence: float
    low_confidence: bool


class VisionReading(Contract):
    """The vision model's answer. It never sees the OCR result."""

    transcription: str
    """Text copied from the picture."""
    description: str
    """What the picture shows, in the model's own words. Not document text."""
    unreadable: list[str]


class Disagreement(Contract):
    """A number or word that only one of the two readers found."""

    kind: Literal["number", "word"]
    text: str
    found_by: Literal["ocr", "vision"]


ImageStatus = Literal["checked", "partly_checked", "not_checked"]


class ImageReading(Contract):
    """What two independent readers found in one picture, kept apart."""

    ocr: list[OcrLine] | None = None
    """None if OCR failed. An empty list means it ran and found no text."""
    vision: VisionReading | None = None
    """None if the vision model failed."""
    disagreements: list[Disagreement] = []
    problems: list[str] = []
    """Anything that kept part of the picture from being read, such as a failed reader."""

    @computed_field
    @property
    def status(self) -> ImageStatus:
        """Worked out from the readers, so it cannot claim more than was read."""
        if self.ocr is None and self.vision is None:
            return "not_checked"
        if self.ocr is None or self.vision is None or self.problems:
            return "partly_checked"
        return "checked"


class ImageAsset(Contract):
    id: str
    filename: str
    """File name inside the document's images folder."""
    media_type: str
    reading: ImageReading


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
QuoteSource = Literal["ocr", "vision_transcription", "vision_description"]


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
    quote_sources: list[QuoteSource] = []
    """For a quote from a picture: every reader whose output contains it. A match
    in the description alone is not document text, so it cannot be confirmed."""

    @model_validator(mode="after")
    def quote_finding_has_location(self) -> Self:
        if self.kind == "quote" and not (self.block_id and self.quote):
            raise ValueError("a quote finding needs a block_id and a quote")
        return self

    @model_validator(mode="after")
    def description_alone_is_not_proof(self) -> Self:
        if self.status == "confirmed" and self.quote_sources == ["vision_description"]:
            raise ValueError("a quote found only in a picture's description needs review")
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
