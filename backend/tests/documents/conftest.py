"""Builds the small documents and pictures these tests need, in memory."""

import io
from collections.abc import Callable
from pathlib import Path

import docx
import pytest
from docx.document import Document
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from lxml import etree
from PIL import Image, ImageDraw, ImageFont

from app.documents.reader import DocxReader

OFFICE = "http://schemas.openxmlformats.org"
RELATIONSHIPS = f"{OFFICE}/officeDocument/2006/relationships"
NAMESPACES = " ".join(
    f'xmlns:{prefix}="{uri}"'
    for prefix, uri in {
        "w": f"{OFFICE}/wordprocessingml/2006/main",
        "wp": f"{OFFICE}/drawingml/2006/wordprocessingDrawing",
        "a": f"{OFFICE}/drawingml/2006/main",
        "c": f"{OFFICE}/drawingml/2006/chart",
        "dgm": f"{OFFICE}/drawingml/2006/diagram",
        "m": f"{OFFICE}/officeDocument/2006/math",
        "r": RELATIONSHIPS,
        "mc": f"{OFFICE}/markup-compatibility/2006",
        "v": "urn:schemas-microsoft-com:vml",
        "o": "urn:schemas-microsoft-com:office:office",
        "cx": "http://schemas.microsoft.com/office/drawing/2014/chartex",
    }.items()
)


def xml(text: str):
    """Parses XML after adding the namespaces to its first tag."""
    end = min(i for i in (text.find(" "), text.find(">"), text.find("/")) if i > 0)
    return parse_xml(f"{text[:end]} {NAMESPACES}{text[end:]}")


def add_xml(document: Document, text: str) -> None:
    body = document.element.body
    body.insert(len(body) - 1, xml(text))  # Before the section settings.


def add_part(document: Document, name: str, content_type: str, reltype: str, text: str) -> str:
    """Adds a part such as a chart, and returns its relationship ID."""
    blob = etree.tostring(xml(text))
    part = Part(PackURI(f"/word/{name}"), content_type, blob, document.part.package)
    return document.part.relate_to(part, f"{RELATIONSHIPS}/{reltype}")


@pytest.fixture
def save(tmp_path: Path) -> Callable[[Document], Path]:
    def write(document: Document) -> Path:
        path = tmp_path / "test.docx"
        document.save(str(path))
        return path

    return write


@pytest.fixture
def read(save) -> Callable[[Document], DocxReader]:
    def run(document: Document) -> DocxReader:
        reader = DocxReader(save(document))
        reader.read()
        return reader

    return run


@pytest.fixture
def document() -> Document:
    return docx.Document()


def picture(text: str = "", size=(400, 80), mode="RGB", back="white", ink="black") -> Image.Image:
    image = Image.new(mode, size, back)
    ImageDraw.Draw(image).text((20, 20), text, fill=ink, font=ImageFont.load_default(28))
    return image


def encoded(image: Image.Image, kind="PNG") -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, kind)
    return buffer.getvalue()
