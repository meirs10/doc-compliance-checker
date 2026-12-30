"""Splits a document into chunks, and shows blocks to a model as text.

A block is never cut in two: findings point at whole blocks.
"""

from app.contracts import Block
from app.tokens import estimate_tokens

CHUNK_TOKENS = 12_000
"""Target size, chosen with evals/scan. A single block that is larger still stays whole."""

OVERLAP_TOKENS = 300
"""How much of a chunk's end is repeated at the start of the next one, so that
"It reaches 50 km" keeps the sentence that says what "it" is."""


def split_into_chunks(
    blocks: list[Block], limit: int = CHUNK_TOKENS, overlap: int = OVERLAP_TOKENS
) -> list[list[Block]]:
    """Put every block in at least one chunk, in document order."""
    chunks: list[list[Block]] = []
    current: list[Block] = []
    for block in blocks:
        size = _size(current)
        is_full = size + _size([block]) > limit
        # A heading is a natural place to cut, unless that leaves a tiny chunk.
        is_good_cut = block.kind == "heading" and size >= limit / 2
        if current and (is_full or is_good_cut):
            chunks.append(current)
            current = _last_blocks(current, overlap)
        current.append(block)
    if current:
        chunks.append(current)
    return chunks


def render_blocks(blocks: list[Block]) -> str:
    """One line per block, starting with its ID, below the headings it is under."""
    lines: list[str] = []
    section: list[str] = []
    for block in blocks:
        if block.section_path != section:
            section = block.section_path
            lines.append(f"Section: {' > '.join(section) or '(none)'}")
        lines.append(_render_block(block))
    return "\n".join(lines)


def _render_block(block: Block) -> str:
    kind = "" if block.kind == "paragraph" else f"({block.kind}) "
    return f"[{block.id}] {kind}{block.text}"


def _size(blocks: list[Block]) -> int:
    return sum(estimate_tokens(_render_block(block)) for block in blocks)


def _last_blocks(blocks: list[Block], limit: int) -> list[Block]:
    """As many whole blocks from the end as fit in the limit."""
    start = len(blocks)
    while start > 0 and _size(blocks[start - 1 :]) <= limit:
        start -= 1
    return blocks[start:]
