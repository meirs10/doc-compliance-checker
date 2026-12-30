"""Checks that no text in the file was left out of the blocks.

It looks at the raw XML on its own, so a kind of content the reader does not
know about still shows up here.
"""

from docx.opc.part import Part

from app.contracts import Block
from app.documents.ooxml import MC, A, Element, W, own_text, root_of, squash

TEXT_PARTS = (
    "wordprocessingml.document.main+xml",
    "wordprocessingml.header+xml",
    "wordprocessingml.footer+xml",
    "wordprocessingml.footnotes+xml",
    "wordprocessingml.endnotes+xml",
    "wordprocessingml.comments+xml",
    "drawingml.diagramData+xml",
)
PARAGRAPHS = (W + "p", A + "p")
NOT_CURRENT = {W + "moveFrom", MC + "Fallback"}


def find_missing_text(parts: list[Part], blocks: list[Block]) -> list[str]:
    """Paragraphs whose letters and digits appear in no block. A very short
    paragraph can match by chance, so this is a safety net, not a proof."""
    read = "\n".join(squash(block.text) for block in blocks)
    missing = []
    position = 0
    for part in parts:
        if not part.content_type.endswith(TEXT_PARTS):
            continue
        for paragraph in root_of(part).iter(*PARAGRAPHS):
            text = _text(paragraph)
            wanted = squash(text)
            # Blocks follow the file's order, so look onward from the last match first.
            found = read.find(wanted, position)
            if found < 0:
                found = read.find(wanted)
            if found < 0:
                missing.append(text.strip())
            else:
                position = found
    return missing


def _text(paragraph: Element) -> str:
    """The paragraph's own text, without text boxes anchored in it."""
    texts = []
    for node in paragraph.iter():
        text = own_text(node) if isinstance(node.tag, str) else None
        if not text:
            continue
        for parent in node.iterancestors():
            if parent.tag in NOT_CURRENT:
                break
            if parent.tag in PARAGRAPHS:
                texts.append(text if parent is paragraph else "")
                break
    return "".join(texts)
