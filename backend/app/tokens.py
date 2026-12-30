"""Rough token counts, used only to choose a path and size chunks."""

CHARS_PER_TOKEN = 3
"""Low on purpose: overestimating size is safer than overfilling a request."""


def estimate_tokens(text: str) -> int:
    return -(-len(text) // CHARS_PER_TOKEN)
