import asyncio
import re
from collections.abc import Callable

from app.contracts import Block, ParsedDocument, Rule, RuleGuide
from app.judging.chunks import split_into_chunks
from app.judging.triage import PASSAGE_TOKENS, RuleCandidates, find_candidates, group_into_passages
from app.llm import LLMBadOutput, LLMRefused
from app.tokens import CHARS_PER_TOKEN

Answer = Callable[[list[str]], list[str]]


class FakeLLM:
    """Answers each call with `answer(IDs of the blocks it was shown)`."""

    def __init__(self, answer: Answer) -> None:
        self.answer = answer
        self.calls: list[list[str]] = []
        self.roles: set[str] = set()

    async def complete_json(self, role, system, parts, schema, **options):
        shown = re.findall(r"^\[(\w+)\]", parts[0].text, flags=re.MULTILINE)
        self.calls.append(shown)
        self.roles.add(role)
        return schema(block_ids=self.answer(shown))


def make_rule() -> Rule:
    guide = RuleGuide(
        interpretation="No measured performance.",
        scope="passage",
        counts=[],
        does_not_count=[],
        tricky_examples=[],
    )
    return Rule(text="No performance figures", guide=guide, approved=True)


def make_document(count: int, tokens: int = 100) -> ParsedDocument:
    text = "x" * tokens * CHARS_PER_TOKEN
    blocks = [Block(id=f"b{n}", kind="paragraph", text=text) for n in range(count)]
    return ParsedDocument(id="d", filename="d.docx", blocks=blocks, token_count=count * tokens)


def scan(document: ParsedDocument, llm: FakeLLM) -> RuleCandidates:
    chunks = split_into_chunks(document.blocks)
    scanned: list[None] = []
    result = asyncio.run(
        find_candidates(document, chunks, make_rule(), llm, lambda: scanned.append(None))
    )
    assert len(scanned) == len(chunks), "progress must also move when a chunk fails"
    return result


def candidate_ids(result: RuleCandidates) -> list[str]:
    return [block_id for passage in result.passages for block_id in passage.candidate_ids]


# --- Scanning ----------------------------------------------------------------


def test_every_block_is_shown_to_the_small_llm():
    document = make_document(100, tokens=250)
    llm = FakeLLM(lambda shown: [])

    result = scan(document, llm)

    assert len(llm.calls) > 1
    assert {block_id for call in llm.calls for block_id in call} == {b.id for b in document.blocks}
    assert llm.roles == {"small"}
    assert (result.passages, result.unscanned) == ([], [])


def test_a_block_flagged_in_two_chunks_is_one_candidate():
    document = make_document(100, tokens=250)
    first, second = split_into_chunks(document.blocks)[:2]
    repeated = first[-1].id
    assert repeated in {block.id for block in second}

    result = scan(document, FakeLLM(lambda shown: [repeated] if repeated in shown else []))

    assert candidate_ids(result) == [repeated]


# --- Chunks that cannot be scanned -------------------------------------------


def test_a_refused_chunk_goes_to_the_smart_llm_and_the_rest_are_still_scanned():
    document = make_document(100, tokens=250)
    chunks = split_into_chunks(document.blocks)

    def answer(shown: list[str]) -> list[str]:
        if "b0" in shown:
            raise LLMRefused("declined")
        return ["b99"] if "b99" in shown else []

    llm = FakeLLM(answer)
    result = scan(document, llm)

    assert result.unscanned == [chunks[0]]
    assert candidate_ids(result) == ["b99"]
    assert len(llm.calls) == len(chunks), "a refusal is not retried"


def test_an_unusable_answer_is_retried_once():
    answers = iter([LLMBadOutput("not JSON"), ["b1"]])

    def answer(shown: list[str]) -> list[str]:
        item = next(answers)
        if isinstance(item, Exception):
            raise item
        return item

    result = scan(make_document(3), FakeLLM(answer))

    assert candidate_ids(result) == ["b1"]
    assert result.unscanned == []


def test_unknown_block_ids_are_never_dropped_silently():
    document = make_document(3)
    llm = FakeLLM(lambda shown: ["b1", "b77"])

    result = scan(document, llm)

    assert len(llm.calls) == 2
    assert result.unscanned == [document.blocks]


# --- Passages ----------------------------------------------------------------


def test_nearby_candidates_share_a_passage_with_context_on_each_side():
    blocks = make_document(20).blocks

    passages = group_into_passages(blocks, {"b0", "b10", "b13"}, context=2)

    assert [[block.id for block in passage.blocks] for passage in passages] == [
        ["b0", "b1", "b2"],
        ["b8", "b9", "b10", "b11", "b12", "b13", "b14", "b15"],
    ]
    assert [passage.candidate_ids for passage in passages] == [["b0"], ["b10", "b13"]]


def test_when_everything_is_flagged_passages_stay_small_and_ids_are_not_repeated():
    blocks = make_document(100).blocks
    everything = [block.id for block in blocks]

    passages = group_into_passages(blocks, set(everything))

    assert [block_id for passage in passages for block_id in passage.candidate_ids] == everything
    assert all(len(passage.blocks) * 100 <= PASSAGE_TOKENS for passage in passages)
