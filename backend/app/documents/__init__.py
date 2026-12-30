"""Component 2: DOCX handling, including tables, charts and images.

PLACEHOLDER. Brief: docs/sessions/2-documents.md
"""

from pathlib import Path

from app.contracts import Block, ExtractionWarning, ParsedDocument, Rule
from app.llm import LLMClient
from app.tokens import estimate_tokens

IS_PLACEHOLDER = True


async def extract_document(
    source: Path,
    images_dir: Path,
    document_id: str,
    filename: str,
    rules: list[Rule],
    llm: LLMClient,
) -> ParsedDocument:
    """Turn a DOCX file into ordered blocks.

    Pictures are saved in `images_dir` and their content is read into blocks.
    Anything that cannot be read becomes a warning instead of being skipped.
    """
    overview, performance = ["1 Overview"], ["2 Performance"]
    blocks = [
        Block(id="b1", kind="heading", text="1 Overview", section_path=overview),
        Block(
            id="b2",
            kind="paragraph",
            text="[SAMPLE] The system is a ground radar, first delivered in 2024.",
            section_path=overview,
        ),
        Block(id="b3", kind="heading", text="2 Performance", section_path=performance),
        Block(
            id="b4",
            kind="paragraph",
            text="[SAMPLE] The maximum detection range is 50 km.",
            section_path=performance,
        ),
        Block(
            id="b5",
            kind="table_row",
            text="[SAMPLE] Parameter: Track capacity | Value: 200 targets",
            section_path=performance,
        ),
    ]
    return ParsedDocument(
        id=document_id,
        filename=filename,
        blocks=blocks,
        warnings=[ExtractionWarning(message="[SAMPLE] The uploaded file was not read.")],
        token_count=sum(estimate_tokens(block.text) for block in blocks),
    )
