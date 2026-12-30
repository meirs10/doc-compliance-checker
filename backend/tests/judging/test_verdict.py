import asyncio
from collections.abc import Callable

import pytest
from pydantic import ValidationError

from app.contracts import (
    Block,
    ImageAsset,
    ImageReading,
    OcrLine,
    ParsedDocument,
    Rule,
    RuleGuide,
    RuleResult,
    VisionReading,
)
from app.documents.images import reading_text
from app.judging import judge_document
from app.judging.triage import Flagged, Passage, RuleCandidates
from app.judging.verdict import (
    POTENTIAL_FROM,
    PROBLEM_FROM,
    Answer,
    Problem,
    Verdict,
    judge_rule,
    read_candidates,
    read_whole,
    to_result,
)
from app.llm import LLMBadOutput, LLMRefused, strict_schema


class FakeLLM:
    """Gives the next prepared answer to each call of the smart LLM."""

    def __init__(self, *answers: list[Problem] | Exception) -> None:
        self.answers = list(answers)
        self.requests: list[str] = []

    async def complete_json(self, role, system, parts, schema, **options):
        assert role == "smart"
        self.requests.append("\n".join(part.text for part in parts))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Answer(problems=answer)


def problem(block_id: str | None, confidence: int, quote: str = "50 km") -> Problem:
    return Problem(
        block_id=block_id,
        quote=quote if block_id else None,
        explanation="Because.",
        confidence=confidence,
    )


def make_rule() -> Rule:
    guide = RuleGuide(
        interpretation="No measured performance.",
        counts=[],
        does_not_count=[],
        tricky_examples=[],
    )
    return Rule(text="No performance figures", guide=guide, approved=True)


def make_document(count: int = 4, text: str = "The range is 50 km.") -> ParsedDocument:
    blocks = [Block(id=f"b{n}", kind="paragraph", text=text) for n in range(count)]
    return ParsedDocument(id="d", filename="d.docx", blocks=blocks, token_count=100)


def flag(document: ParsedDocument, *ids: str) -> RuleCandidates:
    """The first pass flagged these blocks, each in a passage of its own."""
    blocks = {block.id: block for block in document.blocks}
    passages = [Passage(blocks=[blocks[i]], candidate_ids=[i]) for i in ids]
    return RuleCandidates(rule=make_rule(), passages=passages, unscanned=[])


def result_of(verdict: Verdict, document: ParsedDocument | None = None) -> RuleResult:
    return to_result(make_rule(), verdict, document or make_document())


# --- Thresholds --------------------------------------------------------------


@pytest.mark.parametrize(
    ("confidence", "status", "outcome"),
    [
        (100, "confirmed", "violated"),
        (PROBLEM_FROM, "confirmed", "violated"),
        (PROBLEM_FROM - 1, "needs_review", "needs_review"),
        (POTENTIAL_FROM, "needs_review", "needs_review"),
        (POTENTIAL_FROM - 1, "dismissed", "passed"),
    ],
)
def test_confidence_decides_what_the_user_sees(confidence, status, outcome):
    result = result_of(Verdict([problem("b1", confidence)]))

    assert [finding.status for finding in result.findings] == [status]
    assert result.outcome == outcome


def test_the_surest_finding_comes_first():
    result = result_of(Verdict([problem("b0", 20), problem("b1", 90), problem("b2", 50)]))

    assert [finding.block_id for finding in result.findings] == ["b1", "b2", "b0"]


@pytest.mark.parametrize(
    "fields",
    [
        {"block_id": "b1", "quote": "x", "confidence": 101},
        {"block_id": "b1", "quote": "x", "confidence": -1},
        {"block_id": "b1", "quote": None, "confidence": 50},
        {"block_id": None, "quote": "x", "confidence": 50},
    ],
)
def test_an_unusable_problem_is_rejected(fields):
    with pytest.raises(ValidationError):
        Problem(explanation="x", **fields)


def test_the_schema_has_no_number_limits():
    """The provider answers a schema with them with an HTTP 400."""
    text = str(strict_schema(Answer))
    assert "minimum" not in text and "maximum" not in text


# --- Quotes ------------------------------------------------------------------


def test_a_quote_may_differ_in_spaces_quotation_marks_and_dashes():
    document = make_document(1, text="It\u00a0reaches \u201c50\u2013km\u201d today.")

    result = result_of(Verdict([problem("b0", 95, quote='reaches  "50-km"')]), document)

    assert result.findings[0].status == "confirmed"


@pytest.mark.parametrize("block_id", ["b1", "b99"])
def test_a_quote_that_does_not_match_needs_review_and_is_kept(block_id):
    result = result_of(Verdict([problem(block_id, 95, quote="70 km")]))

    assert result.findings[0].status == "needs_review"
    assert "not found" in result.findings[0].explanation


@pytest.mark.parametrize(
    ("holders", "block_id", "status"),
    [(["b2"], "b2", "confirmed"), (["b2", "b3"], "b0", "needs_review")],
)
def test_a_quote_cited_to_the_wrong_block_moves_only_if_the_place_is_clear(
    holders, block_id, status
):
    document = make_document()
    for block in document.blocks:
        block.text = "It weighs 82 kg." if block.id in holders else "Other text."

    [finding] = result_of(Verdict([problem("b0", 95, quote="82 kg")]), document).findings

    assert (finding.block_id, finding.status) == (block_id, status)


@pytest.mark.parametrize(
    ("quote", "sources", "status"),
    [
        ("MAX DEPTH 450 M", ["ocr", "vision_transcription"], "confirmed"),
        ("SERIAL 0118", ["vision_transcription"], "confirmed"),
        ("a sonar plate", ["vision_description"], "needs_review"),
        ("The vision model found", [], "needs_review"),
    ],
)
def test_a_quote_from_a_picture_names_its_readers(quote, sources, status):
    reading = ImageReading(
        ocr=[OcrLine(text="MAXDEPTH 450M", confidence=0.99, low_confidence=False)],
        vision=VisionReading(
            transcription="MAX DEPTH 450 M\nSERIAL 0118",
            description="The type plate of a sonar plate",
            unreadable=[],
        ),
    )
    document = make_document(1)
    document.images = [
        ImageAsset(id="i", filename="i.png", media_type="image/png", reading=reading)
    ]
    text = reading_text(reading) + "\nThe vision model found"
    document.blocks[0] = Block(id="b0", kind="image", text=text, image_id="i")

    [finding] = result_of(Verdict([problem("b0", 95, quote=quote)]), document).findings

    assert (finding.quote_sources, finding.status) == (sources, status)


def test_a_missing_item_has_no_quote_to_check():
    result = result_of(Verdict([problem(None, 95)]))

    assert (result.findings[0].kind, result.findings[0].status) == ("missing", "confirmed")


# --- What is sent ------------------------------------------------------------


def test_a_call_is_made_even_if_nothing_was_flagged():
    """Otherwise a rule like "must have a version history" would pass unread."""
    document = make_document()
    llm = FakeLLM([problem(None, 95)])

    verdict = judge(flag(document), document, llm)

    assert result_of(verdict).outcome == "violated"
    assert len(llm.requests) == 1


def test_a_chunk_that_could_not_be_scanned_is_read_in_full():
    document = make_document()
    found = RuleCandidates(rule=make_rule(), passages=[], unscanned=[document.blocks[:2]])

    assert read_candidates(document, found).passages == [document.blocks[:2]]


def test_evidence_is_joined_in_document_order_without_repeats():
    blocks = make_document(6).blocks
    document = ParsedDocument(id="d", filename="d.docx", blocks=blocks, token_count=1)
    found = RuleCandidates(
        rule=make_rule(),
        passages=[Passage(blocks=blocks[4:6], candidate_ids=["b5"])],
        unscanned=[blocks[0:2], blocks[1:3]],
    )

    assert read_candidates(document, found).passages == [blocks[0:3], blocks[4:6]]


# --- The call ----------------------------------------------------------------


def judge(found: RuleCandidates, document: ParsedDocument, llm: FakeLLM) -> Verdict:
    return asyncio.run(judge_rule(found.rule, read_candidates(document, found), llm))


def test_flagged_blocks_without_an_answer_are_asked_about_again():
    document = make_document()
    llm = FakeLLM([problem("b0", 90)], [problem("b2", 5)])

    verdict = judge(flag(document, "b0", "b2"), document, llm)

    assert [p.block_id for p in verdict.problems] == ["b0", "b2"]
    assert verdict.failure is None
    assert "flagged these blocks: b2." in llm.requests[1]


def test_a_flagged_block_that_never_gets_an_answer_keeps_the_rule_from_passing():
    document = make_document()

    verdict = judge(flag(document, "b0", "b2"), document, FakeLLM([problem("b0", 5)], []))

    assert result_of(verdict).outcome == "not_checked"


def test_an_unusable_answer_is_retried_once():
    document = make_document()

    llm = FakeLLM(LLMBadOutput("not JSON"), [problem("b0", 90)])
    assert judge(flag(document, "b0"), document, llm).failure is None

    llm = FakeLLM(LLMBadOutput("not JSON"), LLMBadOutput("not JSON"))
    assert judge(flag(document, "b0"), document, llm).failure == "not JSON"


def test_a_refusal_is_not_retried_and_keeps_what_was_found_before():
    document = make_document()
    llm = FakeLLM([problem("b0", 90)], LLMRefused("declined"))

    result = result_of(judge(flag(document, "b0", "b2"), document, llm))

    assert (result.outcome, result.not_checked_reason) == ("violated", "declined")
    assert len(llm.requests) == 2


def test_the_same_quote_from_two_attempts_is_one_finding_with_the_higher_confidence():
    document = make_document()
    llm = FakeLLM([problem("b1", 60)], [problem("b1", 80, quote="50  km"), problem("b2", 5)])

    verdict = judge(flag(document, "b1", "b2"), document, llm)

    assert [(p.block_id, p.confidence) for p in verdict.problems] == [("b1", 80), ("b2", 5)]


# --- The whole component -----------------------------------------------------


class RoleLLM:
    """A small LLM that flags `flagged`, and a smart one that gives `answer`."""

    def __init__(self, flagged: list[str], answer: Callable[[], list[Problem]]) -> None:
        self.flagged, self.answer = flagged, answer
        self.roles: list[str] = []

    async def complete_json(self, role, system, parts, schema, **options):
        self.roles.append(role)
        if role == "small":
            return Flagged(block_ids=self.flagged)
        return Answer(problems=self.answer())


@pytest.mark.parametrize(
    ("limit", "path", "roles", "candidates"),
    [(10_000, "direct", {"smart"}, None), (1, "chunked", {"small", "smart"}, 2)],
)
def test_both_paths_end_in_a_verdict(settings, tmp_path, limit, path, roles, candidates):
    settings = settings.model_copy(update={"direct_path_max_tokens": limit})
    llm = RoleLLM(["b1"], lambda: [problem("b1", 90)])
    progress: list[tuple[int, int]] = []

    judgment = asyncio.run(
        judge_document(
            make_document(),
            [make_rule(), make_rule()],
            tmp_path,
            llm,
            settings,
            lambda done, total: progress.append((done, total)),
        )
    )

    assert (judgment.path, judgment.candidate_count) == (path, candidates)
    assert [result.outcome for result in judgment.results] == ["violated", "violated"]
    assert set(llm.roles) == roles
    assert progress[-1][0] == progress[-1][1]


def test_one_failed_rule_does_not_stop_the_others(settings, tmp_path):
    answers = iter([LLMRefused("declined"), [problem("b1", 90)]])

    def answer() -> list[Problem]:
        item = next(answers)
        if isinstance(item, Exception):
            raise item
        return item

    judgment = asyncio.run(
        judge_document(
            make_document(),
            [make_rule(), make_rule()],
            tmp_path,
            RoleLLM([], answer),
            settings,
            lambda *_: None,
        )
    )

    assert [result.outcome for result in judgment.results] == ["not_checked", "violated"]


def test_the_whole_document_is_cached_and_comes_before_the_rule():
    document = make_document()
    sent = []

    class Recorder:
        async def complete_json(self, role, system, parts, schema, **options):
            sent.extend(parts)
            return Answer(problems=[])

    asyncio.run(judge_rule(make_rule(), read_whole(document), Recorder()))

    assert [part.cache for part in sent] == [True, False]
    assert "50 km" in sent[0].text and "No performance figures" in sent[1].text
