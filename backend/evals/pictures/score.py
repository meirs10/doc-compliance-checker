"""Scores saved answers and writes a page for checking them by eye. Calls no model.

Run: uv run python -m evals.pictures.score [results.json]

- Labelled texts: does the text the dataset marks appear in what a reader copied?
- Lone numbers: numbers that no other reader found. Probably misread or invented.
- Skipped numbers: numbers that every other reader found.
The last two compare readers with each other, not with the truth, so they show
where to look and are not an error rate.
"""

import base64
import html
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from statistics import median

from app.documents.compare import find_disagreements
from app.documents.images import open_and_save
from app.documents.ooxml import squash
from app.documents.reader import DocxReader
from evals.pictures.run import DATASET, RESULTS, Answer, PictureResult

OCR = "OCR"


def find_text(quote: str, text: str) -> str:
    """ "found" as one piece, "in parts" if other text is in between, or "missed"."""
    if any(d.found_by == "ocr" for d in find_disagreements(quote.casefold(), text.casefold())):
        return "missed"  # A number or word of the quote is not in the text.
    whole = squash(quote).casefold() in squash(text).casefold()
    return "found" if whole else "in parts"


def copied_texts(result: PictureResult) -> dict[str, str]:
    """The text each reader copied from a picture. Readers that failed are left out."""
    texts = {OCR: "\n".join(line.text for line in result.ocr)}
    for model, answer in result.answers.items():
        if answer.vision:
            texts[model] = answer.vision.transcription
    return texts


def numbers(text: str) -> set[str]:
    return {d.text for d in find_disagreements(text, "") if d.kind == "number"}


def lone_and_skipped(texts: dict[str, str], reader: str) -> tuple[set[str], set[str]]:
    others = [numbers(text) for name, text in texts.items() if name != reader]
    if len(others) < 2:
        return set(), set()  # Too few readers left to say who is wrong.
    own = numbers(texts[reader])
    return own - set.union(*others), set.intersection(*others) - own


def score(results: list[PictureResult], reader: str) -> dict[str, str]:
    readable = [r for r in results if not r.problem]
    violations, alone, with_ocr, in_words = Counter(), Counter(), 0, 0
    lone = skipped = 0
    for result in readable:
        texts = copied_texts(result)
        answer = result.answers.get(reader)
        for label in result.labels:
            here = find_text(label.quote, texts.get(reader, ""))
            alone[here] += 1
            if label.verdict == "violation":
                violations[here] += 1
            if here != "missed" or find_text(label.quote, texts[OCR]) != "missed":
                with_ocr += 1
            elif answer and answer.vision:
                in_words += find_text(label.quote, answer.vision.description) != "missed"
        if reader in texts:
            own_lone, own_skipped = lone_and_skipped(texts, reader)
            lone += len(own_lone)
            skipped += len(own_skipped)

    total, broken = sum(alone.values()), sum(violations.values())
    row = {
        "Labelled texts copied": f"{total - alone['missed']} of {total}",
        "of these, violations": f"{broken - violations['missed']} of {broken}",
        "Lone numbers": str(lone),
        "Skipped numbers": str(skipped),
    }
    if reader == OCR:
        return row
    answers: list[Answer] = [r.answers[reader] for r in readable]
    seconds = [answer.seconds for answer in answers]
    row |= {
        "Copied by it or OCR": f"{with_ocr} of {total}",
        "Only in its description": str(in_words),
        "Pictures failed": str(sum(answer.vision is None for answer in answers)),
        "Pictures retried": str(sum(answer.calls > 1 for answer in answers)),
        "Seconds, median / longest": f"{median(seconds):.0f} / {max(seconds):.0f}",
        "Cost": f"${sum(answer.cost for answer in answers):.3f}",
    }
    return row


def build_page(results: list[PictureResult], rows: dict[str, dict[str, str]]) -> str:
    esc = html.escape
    names = list(dict.fromkeys(name for row in rows.values() for name in row))
    head = "".join(f"<th>{esc(reader)}</th>" for reader in rows)
    body = "".join(
        f"<tr><th>{esc(name)}</th>"
        + "".join(f"<td>{esc(row.get(name, ''))}</td>" for row in rows.values())
        + "</tr>"
        for name in names
    )
    sections = []
    pictures: dict[str, DocxReader] = {}
    for result in results:
        title = f"<h2>{esc(result.document)} {result.image_id}</h2>"
        if result.problem:
            sections.append(f"{title}<p>{esc(result.problem)}</p>")
            continue
        if result.document not in pictures:
            pictures[result.document] = DocxReader(DATASET / f"{result.document}.docx")
            pictures[result.document].read()
        picture = pictures[result.document].pictures[result.image_id]
        with tempfile.TemporaryDirectory() as folder:  # In a format that a browser shows.
            _, name, media_type, _ = open_and_save(result.image_id, picture, Path(folder))
            data = base64.b64encode((Path(folder) / name).read_bytes()).decode()
        image = f'<img src="data:{media_type};base64,{data}">'
        texts = copied_texts(result)
        labels = "".join(
            f"<li>{esc(label.quote)} ({esc(label.verdict)}): "
            + ", ".join(f"{esc(r)} {find_text(label.quote, t)}" for r, t in texts.items())
            + "</li>"
            for label in result.labels
        )
        columns = [f"<div><h3>{OCR}</h3><pre>{esc(texts[OCR])}</pre></div>"]
        for model, answer in result.answers.items():
            if not answer.vision:
                columns.append(f"<div><h3>{esc(model)}</h3><p>{esc(answer.error or '')}</p></div>")
                continue
            lone, skipped = lone_and_skipped(texts, model)
            columns.append(
                f"<div><h3>{esc(model)}</h3><pre>{esc(answer.vision.transcription)}</pre>"
                f"<p>{esc(answer.vision.description)}</p>"
                f"<p>Unreadable: {esc('; '.join(answer.vision.unreadable) or 'nothing')}<br>"
                f"Lone numbers: {esc(', '.join(sorted(lone)) or 'none')}<br>"
                f"Skipped numbers: {esc(', '.join(sorted(skipped)) or 'none')}</p></div>"
            )
        sections.append(f"{title}{image}<ul>{labels}</ul><div class=row>{''.join(columns)}</div>")
    return f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Picture readers</title>
<style>body{{font:15px system-ui;margin:2rem}}img{{max-width:900px;max-height:600px}}
th,td{{text-align:left;padding:.3rem .8rem;border-bottom:1px solid #ccc}}
.row{{display:grid;grid-template-columns:repeat({len(rows)},1fr);gap:1rem}}
pre{{white-space:pre-wrap;background:#f4f4f4;padding:.6rem}}h2{{margin-top:3rem}}</style>
<h1>Picture readers</h1><table><tr><th></th>{head}</tr>{body}</table>{"".join(sections)}</html>
"""


def main() -> None:
    path = RESULTS.with_name(sys.argv[1]) if len(sys.argv) > 1 else RESULTS
    data = json.loads(path.read_text(encoding="utf-8"))
    results = [PictureResult.model_validate(item) for item in data]
    models = list(dict.fromkeys(model for result in results for model in result.answers))
    rows = {reader: score(results, reader) for reader in [OCR, *models]}
    for reader, row in rows.items():
        print(reader)
        for name, value in row.items():
            print(f"  {name}: {value}")
    page = path.with_suffix(".html")
    page.write_text(build_page(results, rows), encoding="utf-8", newline="\n")
    print(f"Wrote {page}")


if __name__ == "__main__":
    main()
