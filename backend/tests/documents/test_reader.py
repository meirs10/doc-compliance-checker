import io
import zipfile

import docx
import pytest

from app.documents.reader import DocxReader
from tests.documents.conftest import add_part, add_xml, encoded, picture

WORD_ML = "application/vnd.openxmlformats-officedocument.wordprocessingml"


def texts(reader, kind=None):
    return [block.text for block in reader.blocks if kind in (None, block.kind)]


def test_blocks_keep_order_kind_and_heading_path(document, read):
    document.add_heading("Performance", level=1)
    document.add_heading("Range", level=2)
    document.add_paragraph("First")
    document.add_paragraph("Item", style="List Bullet")
    document.add_heading("Weight", level=1)
    document.add_paragraph("Second")
    reader = read(document)
    assert [(b.kind, b.text, b.section_path) for b in reader.blocks] == [
        ("heading", "Performance", []),
        ("heading", "Range", ["Performance"]),
        ("paragraph", "First", ["Performance", "Range"]),
        ("list_item", "Item", ["Performance", "Range"]),
        ("heading", "Weight", []),
        ("paragraph", "Second", ["Weight"]),
    ]
    assert [b.id for b in reader.blocks] == ["b1", "b2", "b3", "b4", "b5", "b6"]
    assert reader.warnings == []


def test_current_text_is_read_wherever_word_hides_it(document, read):
    add_xml(
        document,
        "<w:p><w:r><w:t>a</w:t></w:r><w:ins><w:r><w:t>b</w:t></w:r></w:ins>"
        "<w:hyperlink><w:r><w:t>c</w:t></w:r></w:hyperlink>"
        "<w:sdt><w:sdtContent><w:r><w:t>d</w:t></w:r></w:sdtContent></w:sdt></w:p>",
    )
    add_xml(
        document, "<w:sdt><w:sdtContent><w:p><w:r><w:t>e</w:t></w:r></w:p></w:sdtContent></w:sdt>"
    )
    assert texts(read(document)) == ["abcd", "e"]


def test_deleted_text_is_reported_but_not_read(document, read):
    add_xml(
        document,
        "<w:p><w:r><w:t>kept</w:t></w:r>"
        "<w:del><w:r><w:delText>secret</w:delText></w:r></w:del></w:p>",
    )
    reader = read(document)
    assert texts(reader) == ["kept"]
    assert [w.message.startswith("1 passage(s) deleted") for w in reader.warnings] == [True]


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ('<w:r><w:t>5</w:t><w:sym w:font="Symbol" w:char="F0B1"/><w:t>1</w:t></w:r>', "5±1"),
        (
            "<w:r><w:t>10</w:t></w:r><w:r><w:rPr><w:vertAlign w:val='superscript'/></w:rPr>"
            "<w:t>6</w:t></w:r>",
            "10^6",
        ),
        (
            "<m:oMath><m:sSup><m:e><m:r><m:t>10</m:t></m:r></m:e>"
            "<m:sup><m:r><m:t>6</m:t></m:r></m:sup></m:sSup></m:oMath>",
            "10^6",
        ),
    ],
)
def test_symbols_and_raised_digits_keep_their_meaning(document, read, content, expected):
    add_xml(document, f"<w:p>{content}</w:p>")
    reader = read(document)
    assert texts(reader) == [expected]
    assert reader.warnings == []


def fill(table, rows):
    for row, values in zip(table.rows, rows, strict=True):
        for cell, text in zip(row.cells, values, strict=True):
            cell.text = text


def test_table_rows_repeat_their_column_headers(document, read):
    rows = [["Parameter", "Range (km)"], ["Radar", "50"], ["Camera", ""]]
    fill(document.add_table(3, 2), rows)
    assert texts(read(document), "table_row") == [
        "Parameter | Range (km)",
        "Parameter: Radar | Range (km): 50",
        "Parameter: Camera",
    ]


def test_name_and_value_table_has_no_header(document, read):
    fill(document.add_table(2, 2), [["Range", "50 km"], ["Weight", "12 kg"]])
    assert texts(read(document)) == ["Range | 50 km", "Weight | 12 kg"]


def test_merged_cells(document, read):
    table = document.add_table(4, 3)
    names = [["", "Range", ""], ["System", "min", "max"], ["Radar", "1", "50"], ["", "2", "60"]]
    fill(table, names)
    table.cell(0, 1).merge(table.cell(0, 2)).text = "Range"
    table.cell(2, 0).merge(table.cell(3, 0)).text = "Radar"
    for row in table.rows[:2]:
        row._tr.get_or_add_trPr().append(docx.oxml.OxmlElement("w:tblHeader"))
    assert texts(read(document))[2:] == [
        "System: Radar | Range / min: 1 | Range / max: 50",
        "System: Radar | Range / min: 2 | Range / max: 60",
    ]


def test_nested_table_follows_its_row(document, read):
    table = document.add_table(1, 1)
    table.cell(0, 0).text = "outer"
    table.cell(0, 0).add_table(1, 1).cell(0, 0).text = "inner"
    assert texts(read(document)) == ["outer", "inner"]


def test_header_and_footer(document, read):
    section = document.sections[0]
    section.header.paragraphs[0].text = "Restricted"
    section.footer.paragraphs[0].text = "Page"
    document.add_paragraph("Body")
    blocks = read(document).blocks
    assert [(b.kind, b.text) for b in blocks] == [
        ("header", "Restricted"),
        ("paragraph", "Body"),
        ("footer", "Page"),
    ]


def test_notes_follow_the_paragraph_that_refers_to_them(document, read):
    add_part(
        document,
        "footnotes.xml",
        f"{WORD_ML}.footnotes+xml",
        "footnotes",
        '<w:footnotes><w:footnote w:id="0" w:type="separator"><w:p/></w:footnote>'
        '<w:footnote w:id="1"><w:p><w:r><w:t>used</w:t></w:r></w:p></w:footnote>'
        '<w:footnote w:id="2"><w:p><w:r><w:t>unused</w:t></w:r></w:p></w:footnote></w:footnotes>',
    )
    add_xml(
        document, '<w:p><w:r><w:t>A</w:t></w:r><w:r><w:footnoteReference w:id="1"/></w:r></w:p>'
    )
    paragraph = document.add_paragraph("B")
    document.add_comment(paragraph.runs, "remark")
    blocks = read(document).blocks
    assert [(b.kind, b.text) for b in blocks] == [
        ("paragraph", "A"),
        ("footnote", "used"),
        ("paragraph", "B"),
        ("comment", "remark"),
        ("footnote", "unused"),
    ]


def test_text_box_is_read_once_although_word_stores_it_twice(document, read):
    box = "<w:txbxContent><w:p><w:r><w:t>boxed</w:t></w:r></w:p></w:txbxContent>"
    add_xml(
        document,
        "<w:p><w:r><w:t>host</w:t><mc:AlternateContent>"
        f'<mc:Choice Requires="wps"><w:drawing>{box}</w:drawing></mc:Choice>'
        f"<mc:Fallback><w:pict><v:shape>{box}</v:shape></w:pict></mc:Fallback>"
        "</mc:AlternateContent></w:r></w:p>",
    )
    blocks = read(document).blocks
    assert [(b.kind, b.text) for b in blocks] == [("paragraph", "host"), ("text_box", "boxed")]


def test_watermark_and_alt_text(document, read):
    add_xml(
        document,
        '<w:p><w:r><w:pict><v:shape alt="logo"><v:textpath string="DRAFT"/></v:shape></w:pict>'
        "</w:r></w:p>",
    )
    assert texts(read(document)) == ["Alt text: logo", "DRAFT"]


def test_smart_art_text(document, read):
    rel_id = add_part(
        document,
        "diagrams/data1.xml",
        "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml",
        "diagramData",
        "<dgm:dataModel><a:p><a:r><a:t>Step 1</a:t></a:r></a:p></dgm:dataModel>",
    )
    add_xml(document, f'<w:p><w:r><w:drawing><dgm:relIds r:dm="{rel_id}"/></w:drawing></w:r></w:p>')
    assert texts(read(document)) == ["Step 1"]


CHART = """<c:chartSpace><c:chart>
  <c:title><c:tx><c:rich><a:p><a:r><a:t>Detection</a:t></a:r></a:p></c:rich></c:tx></c:title>
  <c:plotArea><c:barChart><c:ser>
    <c:tx><c:strRef><c:strCache><c:pt idx="0"><c:v>Radar</c:v></c:pt></c:strCache></c:strRef></c:tx>
    <c:cat><c:numRef><c:numCache><c:formatCode>m/d/yyyy</c:formatCode>
      <c:pt idx="0"><c:v>45292</c:v></c:pt></c:numCache></c:numRef></c:cat>
    <c:val><c:numRef><c:numCache><c:formatCode>0%</c:formatCode>
      <c:pt idx="0"><c:v>0.95</c:v></c:pt></c:numCache></c:numRef></c:val>
  </c:ser></c:barChart>
  <c:valAx><c:title><c:tx><c:rich><a:p><a:r><a:t>Rate</a:t></a:r></a:p></c:rich></c:tx></c:title>
  </c:valAx></c:plotArea></c:chart></c:chartSpace>"""


@pytest.mark.parametrize(
    ("chart", "text", "warnings"),
    [
        (CHART, "Chart: Detection\nAxis: Rate\nSeries Radar: 2024-01-01 = 95%", 0),
        ("<c:chartSpace><c:chart/></c:chartSpace>", None, 1),
    ],
)
def test_chart_values_come_from_the_file(document, read, chart, text, warnings):
    content_type = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
    rel_id = add_part(document, "charts/chart1.xml", content_type, "chart", chart)
    add_xml(document, f'<w:p><w:r><w:drawing><c:chart r:id="{rel_id}"/></w:drawing></w:r></w:p>')
    reader = read(document)
    assert texts(reader, "chart") == ([text] if text else [])
    assert len(reader.warnings) == warnings


def test_same_picture_twice_is_kept_once_with_both_places(document, read):
    first, second = encoded(picture("A")), encoded(picture("B"))
    document.add_heading("One", level=1)
    document.add_picture(io.BytesIO(first))
    document.add_picture(io.BytesIO(second))
    document.add_heading("Two", level=1)
    document.add_picture(io.BytesIO(first))
    reader = read(document)
    places = [(b.image_id, b.section_path) for b in reader.blocks if b.kind == "image"]
    assert places == [("img1", ["One"]), ("img2", ["One"]), ("img1", ["Two"])]
    assert [p.data for p in reader.pictures.values()] == [first, second]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('<w:drawing><a:blip r:link="rId99"/></w:drawing>', "not stored"),
        ('<w:drawing><c:chart r:id="rId99"/></w:drawing>', "damaged"),
        ("<w:drawing><cx:chart/></w:drawing>", "newer type"),
        ('<w:object><o:OLEObject ProgID="Excel.Sheet.12"/></w:object>', "Excel.Sheet.12"),
    ],
)
def test_what_cannot_be_read_becomes_a_warning_with_its_place(document, read, content, message):
    document.add_heading("Here", level=1)
    add_xml(document, f"<w:p><w:r>{content}</w:r></w:p>")
    (warning,) = read(document).warnings
    assert message in warning.message
    assert warning.section_path == ["Here"]


def test_picture_used_as_a_fill_is_read(document, read):
    rel_id, _ = document.part.get_or_add_image(io.BytesIO(encoded(picture("A"))))
    shape = f'<v:shape><v:fill color="red"/><v:fill r:id="{rel_id}"/><v:imagedata/></v:shape>'
    add_xml(document, f"<w:p><w:r><w:pict>{shape}</w:pict></w:r></w:p>")
    reader = read(document)
    assert [b.image_id for b in reader.blocks] == ["img1"]
    assert reader.warnings == []


def test_file_with_a_missing_part_is_still_read(document, save):
    document.add_paragraph("Text")
    document.add_picture(io.BytesIO(encoded(picture("A"))))
    path = save(document)
    with zipfile.ZipFile(path) as old:
        files = {name: old.read(name) for name in old.namelist() if "media" not in name}
    with zipfile.ZipFile(path, "w") as new:
        for name, data in files.items():
            new.writestr(name, data)
    reader = DocxReader(path)
    reader.read()
    assert texts(reader) == ["Text"]
    assert ["missing from it" in w.message for w in reader.warnings] == [True, False]
    assert "A picture is not stored in the file" in reader.warnings[1].message


def test_text_the_reader_missed_is_reported(document, read, monkeypatch):
    monkeypatch.setattr("app.documents.reader.DocxReader._table", lambda *_: None)
    document.add_paragraph("Seen")
    document.add_table(1, 1).cell(0, 0).text = "Lost 50 km"
    (warning,) = read(document).warnings
    assert '"Lost 50 km"' in warning.message


def test_picture_that_is_only_stored_in_the_file_is_reported(document, read):
    document.add_picture(io.BytesIO(encoded(picture("A"))))
    paragraph = document.paragraphs[-1]._p
    paragraph.getparent().remove(paragraph)
    (warning,) = read(document).warnings
    assert "1 picture(s) are stored in the file but not shown" in warning.message
