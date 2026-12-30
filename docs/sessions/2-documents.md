# Session 2: DOCX handling, including images

**Goal:** turn any DOCX into ordered blocks without losing content silently. If a piece of text is missed here, no later step can find it.

**You own:** `backend/app/documents`, `backend/tests/documents`

**Interface to keep:** `async extract_document(source, images_dir, document_id, filename, llm) -> ParsedDocument`

## Build, in this order

1. **Text.** Headings, paragraphs and lists in document order, each block with its heading path. `document.paragraphs` in python-docx skips tables, headers, footers, footnotes and text boxes, and can miss tracked insertions, so walk the XML body instead.
2. **Tables.** One `table_row` block per row, with the column headers repeated in its text: `Parameter: Range | Value: 50 km`. A "50" without its "Range (km)" header is useless to the judge. Handle merged cells and nested tables.
3. **Other text.** Headers, footers, footnotes, text boxes and comments.
4. **Completeness check.** Compare all the text in the raw XML with the text in the blocks. Add a warning for anything missing.
5. **Word charts.** They usually keep their values in the file (`word/charts/*.xml`). Read them with code, not with the vision model.
6. **Images.** Save each picture in `images_dir`, then read it with OCR and with the vision model, in parallel and without showing either the other's result. Compare them in code. Both results are kept in `ImageAsset.reading`, and each place the picture appears gets an `image` block with `image_id` set. Read identical pictures once.

## Cannot be read

Claude accepts JPEG, PNG, GIF and WebP. Other formats such as EMF and WMF, embedded objects, and pictures whose vision call failed each become an `ExtractionWarning` that says where they are. One unreadable picture must not fail the document.

## Decided

Text deleted with tracked changes is still inside the file and can leak information. It is reported as a warning and not judged.

## Also

- `token_count` chooses the path. Use `estimate_tokens` on the block text.
- Block IDs must be stable: the same file gives the same IDs.
- Large files run in the API process. Move slow parsing off the event loop with `asyncio.to_thread`.

## Done when

- Tests build DOCX files covering each item above and check the blocks and warnings.
- One real Word document with a table, a chart and a picture was checked by eye in the app.
- The checks in `CLAUDE.md` pass.
