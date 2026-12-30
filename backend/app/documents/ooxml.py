"""Names and small helpers for the XML inside a DOCX file."""

import io
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from docx.opc.oxml import serialize_part_xml
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml

Element = Any
"""An lxml element. lxml has no type information."""

_OFFICE = "http://schemas.openxmlformats.org"
_MICROSOFT = "http://schemas.microsoft.com/office"
W = f"{{{_OFFICE}/wordprocessingml/2006/main}}"
WP = f"{{{_OFFICE}/drawingml/2006/wordprocessingDrawing}}"
A = f"{{{_OFFICE}/drawingml/2006/main}}"
C = f"{{{_OFFICE}/drawingml/2006/chart}}"
DGM = f"{{{_OFFICE}/drawingml/2006/diagram}}"
M = f"{{{_OFFICE}/officeDocument/2006/math}}"
R = f"{{{_OFFICE}/officeDocument/2006/relationships}}"
MC = f"{{{_OFFICE}/markup-compatibility/2006}}"
V = "{urn:schemas-microsoft-com:vml}"
O = "{urn:schemas-microsoft-com:office:office}"  # noqa: E741
CX = f"{{{_MICROSOFT}/drawing/2014/chartex}}"
SVG = f"{{{_MICROSOFT}/drawing/2016/SVG/main}}"

IGNORED = {
    # Formatting and settings.
    *(W + name for name in ("pPr", "rPr", "tblPr", "tblGrid", "trPr", "tcPr", "sdtPr", "sectPr")),
    # Field codes. The visible result of a field is ordinary text.
    W + "instrText",
    # Deleted text is counted separately. Moved text is read at its new place.
    W + "del",
    W + "moveFrom",
    # An older copy of what is in the mc:Choice element next to it.
    MC + "Fallback",
}

BREAKS = {W + "tab": "\t", W + "br": "\n", W + "cr": "\n", W + "noBreakHyphen": "-"}

# Characters inserted from the "Symbol" font, which has its own numbering.
SYMBOL_FONT = {
    **{0xB0: "°", 0xB1: "±", 0xA3: "≤", 0xB3: "≥", 0xB4: "×", 0xB8: "÷", 0xB9: "≠", 0xBB: "≈"},
    **{0xA5: "∞", 0xD6: "√", 0x6D: "μ", 0x57: "Ω", 0x44: "Δ", 0x71: "θ", 0x73: "σ", 0x70: "π"},
    **{0x61: "α", 0x62: "β", 0x6C: "λ"},
}


def root_of(part: Part) -> Element:
    return part.element if hasattr(part, "element") else parse_xml(part.blob)


def below(node: Element, *tags: str) -> Iterator[Element]:
    """The closest elements with these tags, looking inside wrappers such as
    content controls and tracked insertions."""
    for child in node:
        if child.tag in tags:
            yield child
        elif child.tag not in IGNORED:
            yield from below(child, *tags)


def value(node: Element | None, path: str) -> str | None:
    """The w:val attribute of a descendant, such as `value(tc, "tcPr/gridSpan")`."""
    for name in path.split("/"):
        node = node.find(W + name) if node is not None else None
    return node.get(W + "val") if node is not None else None


def own_text(node: Element) -> str | None:
    """The text this single element stands for. None if it is not a text element."""
    if node.tag in (W + "t", M + "t", A + "t"):
        return node.text or ""
    if node.tag == W + "sym":
        code = int(node.get(W + "char", "0"), 16)
        if node.get(W + "font") == "Symbol":
            return SYMBOL_FONT.get(code & 0xFF, "[symbol]")
        return "[symbol]" if 0xE000 <= code <= 0xF8FF else chr(code)
    return BREAKS.get(node.tag)


def drawing_lines(node: Element) -> list[str]:
    """Text of the paragraphs in a drawing, a chart or SmartArt."""
    lines = ["".join(t.text or "" for t in p.iter(A + "t")).strip() for p in node.iter(A + "p")]
    return [line for line in lines if line]


def squash(text: str) -> str:
    """Letters and digits only, for comparing text regardless of its layout."""
    return re.sub(r"[\W_]+", "", text)


def without_dead_references(source: Path) -> tuple[io.BytesIO, int]:
    """A copy of the file without references to parts it does not contain, and
    how many of them concerned the document itself."""
    copy, lost = io.BytesIO(), 0
    with ZipFile(source) as old, ZipFile(copy, "w") as new:
        names = set(old.namelist())
        for name in old.namelist():
            data = old.read(name)
            if name.endswith(".rels"):
                folder = "/" + name.rpartition("_rels/")[0].rstrip("/")
                relationships = parse_xml(data)
                for rel in list(relationships):
                    if rel.get("TargetMode") == "External":
                        continue
                    if PackURI.from_rel_ref(folder, rel.get("Target")).membername not in names:
                        relationships.remove(rel)
                        lost += name.startswith("word/")
                data = serialize_part_xml(relationships)
            new.writestr(name, data)
    copy.seek(0)
    return copy, lost
