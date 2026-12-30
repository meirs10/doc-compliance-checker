from app.contracts import Block
from app.judging.chunks import render_blocks, split_into_chunks
from app.tokens import CHARS_PER_TOKEN


def block(number: int, tokens: int = 100, kind: str = "paragraph") -> Block:
    """A block that takes up exactly this many tokens, ID included."""
    label = f"[b{number}] " if kind == "paragraph" else f"[b{number}] ({kind}) "
    return Block(id=f"b{number}", kind=kind, text="x" * (tokens * CHARS_PER_TOKEN - len(label)))


def ids(chunks: list[list[Block]]) -> list[list[str]]:
    return [[block.id for block in chunk] for chunk in chunks]


def test_every_block_is_in_a_chunk_and_no_chunk_is_too_large():
    blocks = [block(n, tokens=20 + n * 37 % 200) for n in range(300)]

    chunks = split_into_chunks(blocks, limit=1000, overlap=100)

    assert len(chunks) > 1
    assert {b.id for chunk in chunks for b in chunk} == {b.id for b in blocks}
    for chunk in chunks:
        assert sum(len(render_blocks([b])) for b in chunk) <= 1100 * CHARS_PER_TOKEN


def test_the_end_of_a_chunk_is_repeated_in_the_next():
    chunks = split_into_chunks([block(n) for n in range(1, 8)], limit=400, overlap=100)

    assert ids(chunks) == [["b1", "b2", "b3", "b4"], ["b4", "b5", "b6", "b7"]]


def test_a_block_larger_than_the_limit_stays_whole():
    chunks = split_into_chunks([block(1), block(2, tokens=900), block(3)], limit=400, overlap=50)

    assert ids(chunks) == [["b1"], ["b2"], ["b3"]]


def test_a_chunk_ends_before_a_heading_once_it_is_half_full():
    blocks = [block(1), block(2), block(3, kind="heading"), block(4)]

    assert ids(split_into_chunks(blocks, limit=400, overlap=0)) == [["b1", "b2"], ["b3", "b4"]]


def test_small_sections_share_a_chunk():
    blocks = [block(n, tokens=20, kind="heading") for n in range(1, 6)]

    assert ids(split_into_chunks(blocks, limit=400)) == [["b1", "b2", "b3", "b4", "b5"]]


def test_an_empty_document_has_no_chunks():
    assert split_into_chunks([]) == []


def test_render_shows_ids_kinds_and_each_section_once():
    radar = ["2 Performance", "2.1 Radar"]
    blocks = [
        Block(id="b1", kind="header", text="SECRET"),
        Block(id="b2", kind="paragraph", text="It reaches 50 km.", section_path=radar),
        Block(id="b3", kind="table_row", text="Range: 50 km", section_path=radar),
    ]

    assert render_blocks(blocks).splitlines() == [
        "[b1] (header) SECRET",
        "Section: 2 Performance > 2.1 Radar",
        "[b2] It reaches 50 km.",
        "[b3] (table_row) Range: 50 km",
    ]
