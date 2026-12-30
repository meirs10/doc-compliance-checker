# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["python-docx", "pydantic", "pillow", "rapidocr>=3.10.1", "onnxruntime>=1.32.0"]
# ///
"""Turns a DOCX file into parts an agent can read. Calls no model and no network service.

The code in the `app` folder is an exact copy of the DOCX reader of the Doc
Compliance Checker.
"""

import argparse
import asyncio
import io
import sys
from pathlib import Path

from docx.opc.exceptions import PackageNotFoundError
from PIL import Image, ImageOps

from app.contracts import (
    Block,
    ExtractionWarning,
    ImageAsset,
    ImageReading,
    ParsedDocument,
    new_id,
)
from app.documents.ocr import read_text
from app.documents.reader import DocxReader, Picture
from app.judging.chunks import render_blocks
from app.tokens import estimate_tokens
from parts import split_into_parts

UNREADABLE = "application/octet-stream"
"""Media type of a picture that could not be opened, such as some EMF drawings."""


def extract(source: Path, folder: Path) -> ParsedDocument:
    """Read the document and write everything the agent needs into `folder`."""
    reader = DocxReader(source)
    reader.read()

    (folder / "images").mkdir(parents=True)
    (folder / "answers").mkdir()
    (folder / ".gitignore").write_text("*\n")  # The document may be confidential.
    images = {
        image_id: read_picture(image_id, picture, folder / "images")
        for image_id, picture in reader.pictures.items()
    }

    warnings = list(reader.warnings)
    for block in reader.blocks:
        if block.image_id is None:
            continue
        # Only what OCR read: a quote from a picture is later looked up in this text.
        reading = images[block.image_id].reading
        block.text = "\n".join(line.text for line in reading.ocr or [])
        if reading.problems:
            message = f"Picture {block.image_id}: {' '.join(reading.problems)}"
            warnings.append(ExtractionWarning(message=message, section_path=block.section_path))

    document = ParsedDocument(
        id=folder.name,
        filename=source.name,
        blocks=reader.blocks,
        images=list(images.values()),
        warnings=warnings,
        token_count=sum(estimate_tokens(block.text) for block in reader.blocks),
    )
    (folder / "document.json").write_text(document.model_dump_json(indent=1), encoding="utf-8")
    parts = split_into_parts(document.blocks)
    for number, blocks in enumerate(parts, 1):
        text = render_part(number, len(parts), blocks, images)
        (folder / f"part-{number:02}.md").write_text(text, encoding="utf-8")
    return document


def read_picture(image_id: str, picture: Picture, images_dir: Path) -> ImageAsset:
    """Save the picture as PNG for the agent to look at, and read its text with OCR."""
    problems = []
    try:
        original = Image.open(io.BytesIO(picture.data))
        if getattr(original, "n_frames", 1) > 1:
            problems.append("Only the first page or frame was read.")
        image = _on_grey(ImageOps.exif_transpose(original))
        image.save(images_dir / f"{image_id}.png")
    except Exception as exc:  # Pillow raises many types for a damaged picture.
        filename = f"{image_id}.bin"
        (images_dir / filename).write_bytes(picture.data)
        problem = f"It could not be opened ({picture.content_type}, {type(exc).__name__})."
        reading = ImageReading(problems=[problem])
        return ImageAsset(id=image_id, filename=filename, media_type=UNREADABLE, reading=reading)

    try:
        lines = asyncio.run(read_text(image))
    except Exception as exc:
        lines = None
        problems.append(f"OCR failed ({type(exc).__name__}).")
    reading = ImageReading(ocr=lines, problems=problems)
    return ImageAsset(
        id=image_id, filename=f"{image_id}.png", media_type="image/png", reading=reading
    )


def _on_grey(image: Image.Image) -> Image.Image:
    """Black and white text on a transparent background both stay visible on grey."""
    if not image.has_transparency_data:
        return image.convert("RGB")
    image = image.convert("RGBA")
    background = Image.new("RGB", image.size, "grey")
    background.paste(image, mask=image.getchannel("A"))
    return background


def render_part(number: int, total: int, blocks: list[Block], images: dict[str, ImageAsset]) -> str:
    lines = [f"Part {number} of {total}"]
    for block in blocks:
        if block.image_id and images[block.image_id].media_type != UNREADABLE:
            filename = images[block.image_id].filename
            lines.append(f"Look at images/{filename} ({block.image_id}, block {block.id}).")
    return "\n".join(lines) + f"\n\n<document>\n{render_blocks(blocks)}\n</document>\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("docx", type=Path)
    arguments.add_argument("--out", type=Path, default=Path("compliance-checks"))
    options = arguments.parse_args()
    source: Path = options.docx
    if source.suffix.lower() != ".docx" or not source.is_file():
        sys.exit(f"Not a .docx file: {source}")

    folder = (options.out / f"{source.stem}-{new_id()}").resolve()
    try:
        document = extract(source, folder)
    except PackageNotFoundError:
        sys.exit("The file is not a valid .docx. It may be damaged or password protected.")
    if not document.blocks:
        sys.exit("No content was found in the document, so there is nothing to check.")

    print(f"Folder: {folder}")
    print(f"Parts to read: {len(split_into_parts(document.blocks))}")
    print(f"Pictures: {len(document.images)}")
    for warning in document.warnings:
        print(f"Warning: {warning.message}")


if __name__ == "__main__":
    main()
