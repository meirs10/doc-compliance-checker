"""Component 2: DOCX handling, including tables, charts and images.

`reader` turns the XML into blocks, `images` reads each picture with OCR and a
vision model. Brief: docs/sessions/2-documents.md
"""

import asyncio
from pathlib import Path

from app.contracts import ExtractionWarning, ImageAsset, ParsedDocument, Rule
from app.documents.images import read_picture, reading_text
from app.documents.reader import DocxReader, Picture
from app.llm import LLMClient
from app.tokens import estimate_tokens

IS_PLACEHOLDER = False

PICTURES_AT_ONCE = 8
"""Limits memory. LLM_MAX_CONCURRENCY limits the calls to the vision model."""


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
    reader = DocxReader(source)
    await asyncio.to_thread(reader.read)

    slots = asyncio.Semaphore(PICTURES_AT_ONCE)

    async def read(image_id: str, picture: Picture) -> ImageAsset:
        async with slots:
            return await read_picture(image_id, picture, images_dir, rules, llm)

    images = await asyncio.gather(*(read(*item) for item in reader.pictures.items()))

    readings = {image.id: image.reading for image in images}
    warnings = list(reader.warnings)
    for block in reader.blocks:
        if block.image_id is None:
            continue
        reading = readings[block.image_id]
        block.text = reading_text(reading)
        if reading.status != "checked":
            status = reading.status.replace("_", " ")
            message = f"A picture was {status}. {' '.join(reading.problems)}"
            warnings.append(ExtractionWarning(message=message, section_path=block.section_path))

    return ParsedDocument(
        id=document_id,
        filename=filename,
        blocks=reader.blocks,
        images=images,
        warnings=warnings,
        token_count=sum(estimate_tokens(block.text) for block in reader.blocks),
    )
