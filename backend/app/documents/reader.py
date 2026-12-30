"""Turns the XML of a DOCX file into ordered blocks.

python-docx lists only the plain paragraphs of the body, so this walks the XML
itself. Elements it does not know are walked through, not skipped.
"""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import docx
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.part import Part

from app.contracts import Block, BlockKind, ExtractionWarning
from app.documents.charts import read_chart
from app.documents.completeness import TEXT_PARTS, find_missing_text
from app.documents.ooxml import (
    CX,
    DGM,
    IGNORED,
    MC,
    SVG,
    WP,
    A,
    C,
    Element,
    M,
    O,
    R,
    V,
    W,
    below,
    drawing_lines,
    own_text,
    root_of,
    value,
    without_dead_references,
)

ALT_TEXT = {WP + "docPr", V + "shape"}
NOTES = {W + "footnoteReference", W + "endnoteReference", W + "commentReference"}
# Everything anchored in a paragraph that becomes blocks of its own after it.
ATTACHED = NOTES | {
    W + "txbxContent",
    A + "txBody",
    A + "blip",
    V + "imagedata",
    V + "fill",
    V + "textpath",
    C + "chart",
    CX + "chart",
    DGM + "relIds",
    O + "OLEObject",
}
# Without these, 10 with a raised 6 would read as 106.
MATH_SIGNS = {M + "sup": "^", M + "sub": "_", M + "den": "/"}


@dataclass
class Picture:
    data: bytes
    content_type: str


@dataclass
class _Cell:
    column: int
    span: int
    text: str
    merged: bool
    """Continues a cell from the row above."""


@dataclass
class DocxReader:
    """Call `read` once, then use `blocks`, `pictures` and `warnings`. Image
    blocks come out empty: their text is filled in when the pictures are read."""

    source: Path
    blocks: list[Block] = field(default_factory=list)
    pictures: dict[str, Picture] = field(default_factory=dict)
    warnings: list[ExtractionWarning] = field(default_factory=list)

    def read(self) -> None:
        self._path: list[tuple[int, str]] = []
        self._main = self._open()
        self._styles = {
            style.get(W + "styleId"): style
            for part in self._related(RT.STYLES)
            for style in root_of(part).iter(W + "style")
        }
        self._notes: dict[tuple[str, str], tuple[Element, Part, BlockKind]] = {}
        self._load_notes(RT.FOOTNOTES, "footnote", "footnote")
        self._load_notes(RT.ENDNOTES, "endnote", "footnote")
        self._load_notes(RT.COMMENTS, "comment", "comment")
        self._image_ids: dict[str, str] = {}
        self._drawn_twice: set[str] = set()

        for fill in self._main.element.iterchildren(W + "background"):
            self._read_attached(self._inline(fill)[1], self._main)
        self._path = [(0, "(page header)")]
        for part in self._related(RT.HEADER):
            self._story(root_of(part), part, "header")
        self._path = []
        self._story(self._main.element.body, self._main)
        self._path = [(0, "(notes without a reference in the text)")]
        for key in list(self._notes):
            self._note(key)
        self._path = [(0, "(page footer)")]
        for part in self._related(RT.FOOTER):
            self._story(root_of(part), part, "footer")
        self._path = []
        self._report_what_is_left()

    def _open(self) -> Part:
        """Word opens a file that refers to a missing part, such as a lost
        picture, but python-docx refuses. Drop those references and say so."""
        try:
            return docx.Document(str(self.source)).part
        except KeyError:
            repaired, lost = without_dead_references(self.source)
        if lost:
            self._warn(f"The file refers to {lost} part(s) that are missing from it.")
        return docx.Document(repaired).part

    def _related(self, reltype: str) -> list[Part]:
        parts = {
            rel.target_part.partname: rel.target_part
            for rel in self._main.rels.values()
            if rel.reltype == reltype and not rel.is_external
        }
        return list(parts.values())

    def _load_notes(self, reltype: str, name: str, kind: BlockKind) -> None:
        for part in self._related(reltype):
            for note in root_of(part).iter(W + name):
                if note.get(W + "type", "normal") == "normal":  # Others are separator lines.
                    self._notes[name, note.get(W + "id")] = (note, part, kind)

    def _add(self, kind: BlockKind, text: str, image_id: str | None = None) -> None:
        self.blocks.append(
            Block(
                id=f"b{len(self.blocks) + 1}",
                kind=kind,
                text=text,
                section_path=[heading for _, heading in self._path],
                image_id=image_id,
            )
        )

    def _warn(self, message: str) -> None:
        path = [heading for _, heading in self._path]
        self.warnings.append(ExtractionWarning(message=message, section_path=path))

    # --- Paragraphs ----------------------------------------------------------

    def _story(self, container: Element, part: Part, kind: BlockKind | None = None) -> None:
        """Reads a run of paragraphs and tables. `kind` is set outside the body."""
        for node in below(container, W + "p", W + "tbl", W + "altChunk"):
            if node.tag == W + "p":
                self._paragraph(node, part, kind)
            elif node.tag == W + "tbl":
                self._table(node, part, kind)
            else:
                self._warn("Another file is inserted here. It was not opened.")

    def _paragraph(self, p: Element, part: Part, kind: BlockKind | None) -> None:
        text, attached = self._inline(p)
        if text:
            level = self._heading_level(p) if kind is None else None
            if level is not None:
                while self._path and self._path[-1][0] >= level:
                    self._path.pop()
                self._add("heading", text)
                self._path.append((level, text))
            else:
                self._add(kind or ("list_item" if self._is_list_item(p) else "paragraph"), text)
        self._read_attached(attached, part)

    def _inline(self, node: Element) -> tuple[str, list[Element]]:
        """The text of a paragraph, and what is anchored in it."""
        text: list[str] = []
        attached: list[Element] = []
        self._collect(node, text, attached)
        return "".join(text).strip(), attached

    def _collect(self, node: Element, text: list[str], attached: list[Element]) -> None:
        for child in node:
            tag = child.tag
            if tag == MC + "AlternateContent":
                self._collect_alternate(child, text, attached)
                continue
            if tag in IGNORED or not isinstance(tag, str):
                continue
            if (own := own_text(child)) is not None:
                text.append(own)
                continue
            if tag in ATTACHED | ALT_TEXT:
                attached.append(child)
                if tag != V + "shape":  # A shape holds more than its alt text.
                    continue
            if tag in MATH_SIGNS:
                text.append(MATH_SIGNS[tag])
            elif tag == W + "r" and value(child, "rPr/vertAlign") == "superscript":
                raised = child.findtext(W + "t") or ""
                if raised and raised[0] in "0123456789+-−–":
                    text.append("^")
            self._collect(child, text, attached)

    def _collect_alternate(self, node: Element, text: list[str], attached: list[Element]) -> None:
        """Word stores newer content twice: as itself, then as an older
        equivalent. Take the first version we can read."""
        first = None
        for option in node:
            found_text, found = [], []
            self._collect(option, found_text, found)
            first = first or (found_text, found)
            if found_text or any(item.tag not in ALT_TEXT | {CX + "chart"} for item in found):
                first = (found_text, found)
                break
        if first:
            text += first[0]
            attached += first[1]

    def _property(self, p: Element, path: str) -> str | None:
        """A setting of the paragraph, or of the style it is based on."""
        found = value(p, f"pPr/{path}")
        style = self._styles.get(value(p, "pPr/pStyle"))
        for _ in range(20):  # Styles can be based on other styles.
            if found is not None or style is None:
                break
            found = value(style, f"pPr/{path}")
            style = self._styles.get(value(style, "basedOn"))
        return found

    def _heading_level(self, p: Element) -> int | None:
        level = int(self._property(p, "outlineLvl") or 9)
        return level if level < 9 else None  # 9 means body text.

    def _is_list_item(self, p: Element) -> bool:
        return self._property(p, "numPr/numId") not in (None, "0")

    # --- Tables --------------------------------------------------------------

    def _table(self, table: Element, part: Part, kind: BlockKind | None) -> None:
        """One block per row, with the column headers repeated in its text."""
        rows: list[list[_Cell]] = []
        attached: list[list[Element]] = []
        marked: list[bool] = []
        for tr in below(table, W + "tr"):
            cells, anchored = self._row(tr, rows[-1] if rows else [])
            rows.append(cells)
            attached.append(anchored)
            marked.append(tr.find(f"{W}trPr/{W}tblHeader") is not None)

        width = max((c.column + c.span for cells in rows for c in cells), default=0)
        header_rows = _find_header_rows(rows, marked, width)
        for index, cells in enumerate(rows):
            if index in header_rows or _is_full_width(cells, width):
                texts = [cell.text for cell in cells if cell.text]
            else:
                headers = [rows[i] for i in header_rows]
                texts = [_with_header(cell, headers) for cell in cells if cell.text]
            if texts:
                self._add(kind or "table_row", " | ".join(texts))
            self._read_attached(attached[index], part)

    def _row(self, tr: Element, above: list[_Cell]) -> tuple[list[_Cell], list[Element]]:
        cells: list[_Cell] = []
        attached: list[Element] = []
        column = int(value(tr, "trPr/gridBefore") or 0)
        for tc in below(tr, W + "tc"):
            lines = []
            for node in below(tc, W + "p", W + "tbl"):
                if node.tag == W + "tbl":
                    attached.append(node)
                    continue
                line, anchored = self._inline(node)
                lines += [line] if line else []
                attached += anchored
            text = "\n".join(lines)
            merge = tc.find(f"{W}tcPr/{W}vMerge")
            merged = merge is not None and merge.get(W + "val", "continue") == "continue"
            if merged and not text:
                text = next((cell.text for cell in above if cell.column == column), "")
            span = int(value(tc, "tcPr/gridSpan") or 1)
            cells.append(_Cell(column, span, text, merged))
            column += span
        return cells, attached

    # --- Content anchored in a paragraph -------------------------------------

    def _read_attached(self, attached: list[Element], part: Part) -> None:
        for node in attached:
            try:
                self._read_one(node, part)
            except (KeyError, ValueError, SyntaxError):  # A missing or damaged part.
                self._warn("Something placed here is damaged in the file and was not checked.")

    def _read_one(self, node: Element, part: Part) -> None:
        tag = node.tag
        if tag == W + "tbl":
            self._table(node, part, None)
        elif tag == W + "txbxContent":
            self._story(node, part, "text_box")
        elif tag in NOTES:
            self._note((tag.removeprefix(W).removesuffix("Reference"), node.get(W + "id")))
        elif tag in ALT_TEXT:
            alt = " ".join(filter(None, (node.get(n) for n in ("title", "descr", "alt"))))
            if alt.strip():
                self._add("text_box", f"Alt text: {alt.strip()}")
        elif tag == V + "textpath":  # WordArt, such as a watermark.
            self._lines("text_box", [node.get("string", "")])
        elif tag == A + "txBody":
            self._lines("text_box", drawing_lines(node))
        elif tag == DGM + "relIds":  # SmartArt keeps its text in another part.
            data = part.related_parts[node.get(R + "dm")]
            self._lines("text_box", drawing_lines(root_of(data)))
        elif tag == C + "chart":
            text, has_values = read_chart(part.related_parts[node.get(R + "id")])
            self._lines("chart", [text])
            if not has_values:
                self._warn("A chart has no saved values, so its data was not checked.")
        elif tag == CX + "chart":
            self._warn("A chart of a newer type could not be read, so it was not checked.")
        elif tag == O + "OLEObject":
            name = node.get("ProgID", "unknown type")
            self._warn(f"An embedded file ({name}) was not opened. Only its preview was read.")
        else:
            self._picture(node, part)

    def _lines(self, kind: BlockKind, lines: list[str]) -> None:
        for line in lines:
            if line.strip():
                self._add(kind, line.strip())

    def _note(self, key: tuple[str, str]) -> None:
        if key in self._notes:
            note, part, kind = self._notes.pop(key)
            self._story(note, part, kind)

    def _picture(self, node: Element, part: Part) -> None:
        for vector in node.iter(SVG + "svgBlip"):  # The same picture again, as SVG.
            self._drawn_twice.add(_hash(part.related_parts[vector.get(R + "embed")].blob))
        rel_id = node.get(R + "embed") or node.get(R + "id") or node.get(R + "link")
        if rel_id is None:
            return  # A plain colour fill or an empty picture frame.
        rel = part.rels.get(rel_id)
        if rel is None or rel.is_external:
            self._warn("A picture is not stored in the file, so it was not checked.")
            return
        data = rel.target_part.blob
        image_id = self._image_ids.setdefault(_hash(data), f"img{len(self._image_ids) + 1}")
        self.pictures.setdefault(image_id, Picture(data, rel.target_part.content_type))
        self._add("image", "", image_id)

    # --- Completeness --------------------------------------------------------

    def _report_what_is_left(self) -> None:
        parts = list(self._main.package.iter_parts())
        missing = find_missing_text(parts, self.blocks)
        if missing:
            samples = "; ".join(f'"{text[:80]}"' for text in missing[:5])
            self._warn(f"{len(missing)} paragraph(s) could not be placed in the text: {samples}")

        # Pictures of the theme and of saved templates are not document content.
        unused = {
            _hash(rel.target_part.blob)
            for part in parts
            if part.content_type.endswith(TEXT_PARTS)
            for rel in part.rels.values()
            if rel.reltype == RT.IMAGE and not rel.is_external
        } - (self._image_ids.keys() | self._drawn_twice)
        if unused:
            self._warn(
                f"{len(unused)} picture(s) are stored in the file but not shown in the text, "
                "such as a deleted picture or a bullet symbol. They were not checked."
            )

        deleted = sum(
            next(node.iter(W + "delText"), None) is not None
            for part in parts
            if part.content_type.endswith(TEXT_PARTS)
            for node in root_of(part).iter(W + "del")
        )
        if deleted:
            self._warn(
                f"{deleted} passage(s) deleted with tracked changes are still stored in the file. "
                "They were not checked, but anyone who opens the file can read them."
            )


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_full_width(cells: list[_Cell], width: int) -> bool:
    return len(cells) == 1 and cells[0].span == width


def _find_header_rows(rows: list[list[_Cell]], marked: list[bool], width: int) -> list[int]:
    """The rows whose text labels the columns. A wrong guess repeats some text;
    a missed header would leave a bare "50" with no meaning."""
    first = 0
    while first < len(rows) and _is_full_width(rows[first], width):
        first += 1  # A title above the table.
    if width < 2 or len(rows) - first < 2:
        return []
    last = first
    if marked[first]:
        while last + 1 < len(rows) and marked[last + 1]:
            last += 1
    elif len(rows[first]) == 2 and any(char.isdigit() for char in rows[first][1].text):
        return []  # "Range | 50 km" is already a name and its value.
    else:
        while last + 1 < len(rows) - 1 and any(cell.merged for cell in rows[last + 1]):
            last += 1  # A header cell that spans two rows.
    return list(range(first, last + 1))


def _with_header(cell: _Cell, header_rows: list[list[_Cell]]) -> str:
    labels: list[str] = []
    for header in header_rows:
        for above in header:
            overlaps = above.column < cell.column + cell.span and (
                cell.column < above.column + above.span
            )
            if overlaps and above.text and above.text not in labels:
                labels.append(above.text)
    return f"{' / '.join(labels)}: {cell.text}" if labels else cell.text
