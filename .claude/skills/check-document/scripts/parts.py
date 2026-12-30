"""How the document is split for the agent. Both scripts must split it the same way."""

from app.contracts import Block
from app.judging.chunks import split_into_chunks

PART_TOKENS = 3_000
"""Smaller than the app's chunks: the agent checks every rule in one reading, and
the skill was tested with this size."""


def split_into_parts(blocks: list[Block]) -> list[list[Block]]:
    return split_into_chunks(blocks, limit=PART_TOKENS)
