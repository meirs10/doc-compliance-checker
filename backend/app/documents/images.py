"""Reads one picture with two independent readers and compares them in code."""

import asyncio
import io
import logging
import sys
from pathlib import Path

from PIL import Image, ImageOps, ImageStat

from app.contracts import ImageAsset, ImageReading, Rule
from app.documents.compare import find_disagreements
from app.documents.ocr import read_text
from app.documents.reader import Picture
from app.documents.vision import describe
from app.llm import LLMClient, LLMError

log = logging.getLogger(__name__)

# Formats a browser and the vision model can open, saved as they are.
SAVED_AS_IS = {"PNG": "png", "JPEG": "jpeg", "MPO": "jpeg", "GIF": "gif", "WEBP": "webp"}
CONVERTED_TO_PNG = {"BMP", "TIFF", "WMF"}
DRAWING_DPI = 200
"""EMF and WMF hold drawing commands. At this size a page-wide drawing is about
1,700 pixels, enough for small text and still sent to the model in one piece."""


class UnreadablePicture(Exception):
    """The picture cannot be opened, so neither reader can run."""


async def read_picture(
    image_id: str, picture: Picture, images_dir: Path, rules: list[Rule], llm: LLMClient
) -> ImageAsset:
    try:
        image, filename, media_type, problems = await asyncio.to_thread(
            open_and_save, image_id, picture, images_dir
        )
    except UnreadablePicture as exc:
        filename = f"{image_id}.bin"
        (images_dir / filename).write_bytes(picture.data)
        return ImageAsset(
            id=image_id,
            filename=filename,
            media_type="application/octet-stream",
            reading=ImageReading(problems=[str(exc)]),
        )

    ocr, vision = await asyncio.gather(
        read_text(image), describe(image, rules, llm), return_exceptions=True
    )
    # OCR is not retried: the same picture would fail the same way.
    if isinstance(ocr, BaseException):
        problems.append(_failure("OCR", ocr))
        ocr = None
    if isinstance(vision, BaseException):
        problems.append(_failure("The vision model", vision))
        vision = None
    disagreements = []
    if ocr is not None and vision is not None:
        ocr_text = "\n".join(line.text for line in ocr)
        disagreements = find_disagreements(ocr_text, vision.transcription)
    reading = ImageReading(ocr=ocr, vision=vision, disagreements=disagreements, problems=problems)
    return ImageAsset(id=image_id, filename=filename, media_type=media_type, reading=reading)


def _failure(reader: str, error: BaseException) -> str:
    if not isinstance(error, Exception):
        raise error  # The check was cancelled.
    log.warning("%s failed on a picture", reader, exc_info=error)
    reason = str(error) if isinstance(error, LLMError) else type(error).__name__
    return f"{reader} failed: {reason}"


def open_and_save(
    image_id: str, picture: Picture, images_dir: Path
) -> tuple[Image.Image, str, str, list[str]]:
    try:
        original = Image.open(io.BytesIO(picture.data))
        kind = original.format or ""
        if kind not in SAVED_AS_IS.keys() | CONVERTED_TO_PNG:
            raise UnreadablePicture(f"{kind} pictures are not supported.")
        if kind == "WMF":  # Pillow's name for EMF too.
            if sys.platform != "win32":
                raise UnreadablePicture("EMF and WMF pictures can only be read on Windows.")
            original.load(dpi=DRAWING_DPI)
        frames = getattr(original, "n_frames", 1) if kind != "MPO" else 1
        image = _flatten(ImageOps.exif_transpose(original))
    except UnreadablePicture:
        raise
    except Image.UnidentifiedImageError as exc:
        raise UnreadablePicture(f"{picture.content_type} pictures are not supported.") from exc
    except Exception as exc:
        log.warning("Could not open %s", image_id, exc_info=exc)
        raise UnreadablePicture("The picture is damaged or too large to open.") from exc

    problems = [f"Only the first of its {frames} pages or frames was read."] if frames > 1 else []
    extension = SAVED_AS_IS.get(kind, "png")
    path = images_dir / f"{image_id}.{extension}"
    if kind in SAVED_AS_IS:
        path.write_bytes(picture.data)
    else:
        image.save(path)
    return image, path.name, f"image/{extension}", problems


def _flatten(image: Image.Image) -> Image.Image:
    """Plain RGB. Transparent areas get a background that the content stands out
    from: white text on a transparent background would vanish on white."""
    if not image.has_transparency_data:
        return image.convert("RGB")
    image = image.convert("RGBA")
    alpha = image.getchannel("A")
    visible = alpha.point(lambda a: 255 if a > 127 else 0)
    brightness = ImageStat.Stat(image.convert("L"), visible).mean[0] if visible.getbbox() else 0
    background = Image.new("RGB", image.size, "black" if brightness > 200 else "white")
    background.paste(image, mask=alpha)
    return background


def reading_text(reading: ImageReading) -> str:
    """What the judge reads. The separate fields stay in the image's reading."""
    status = reading.status.replace("_", " ")
    lines = [f"[From a picture, {status}]", *reading.problems]
    if reading.ocr is not None:
        lines.append("Text found by OCR:" if reading.ocr else "OCR found no text.")
        for line in reading.ocr:
            mark = "[low confidence] " if line.low_confidence else ""
            lines.append(mark + line.text)
    if reading.vision is not None:
        vision = reading.vision
        if vision.transcription.strip():
            lines += ["Text copied by the vision model:", vision.transcription]
        else:
            lines.append("The vision model found no text.")
        lines += ["Description by the vision model:", vision.description]
        if vision.unreadable:
            lines.append(f"Unreadable: {'; '.join(vision.unreadable)}")
    for reader, name in (("ocr", "OCR"), ("vision", "the vision model")):
        only = [d.text for d in reading.disagreements if d.found_by == reader]
        if only:
            lines.append(f"The readers disagree. Found only by {name}: {', '.join(only)}")
    return "\n".join(lines)
