"""Turns the labelled Word files into the frozen JSON files that `run` reads.

Pictures get the text they have in the app: the saved answers of the app's vision
model and OCR, from evals/pictures. So no LLM is called, and every setup reads
the same words.

Needs app/documents, evals/dataset and evals/pictures.
Run: uv run python evals/scan/prepare.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from app.documents.compare import find_disagreements  # noqa: E402
from app.documents.images import reading_text  # noqa: E402
from app.documents.reader import DocxReader  # noqa: E402

from app.contracts import ImageReading  # noqa: E402
from app.tokens import estimate_tokens  # noqa: E402

DATASET = Path("evals/dataset")
PICTURES = Path("evals/pictures/results.json")
TARGET = Path(__file__).parent / "documents"
VISION_MODEL = "google/gemini-3.8-flash"

DOCUMENTS = [
    "design-organisation-exposition",
    "satcom-operations",
    "systems-engineering-plan",
    "trainee-welfare",
]
"""Those above the limit of the direct path."""


def picture_text(result: dict) -> str:
    """The same steps as in app/documents/images.py, on saved answers."""
    vision = result["answers"][VISION_MODEL]["vision"]
    if result["problem"] or vision is None:
        raise SystemExit(f"{result['document']} {result['image_id']} was not read")
    ocr_text = "\n".join(line["text"] for line in result["ocr"])
    disagreements = find_disagreements(ocr_text, vision["transcription"])
    return reading_text(ImageReading(ocr=result["ocr"], vision=vision, disagreements=disagreements))


def prepare(name: str, pictures: dict[str, str]) -> None:
    reader = DocxReader(DATASET / f"{name}.docx")
    reader.read()
    for block in reader.blocks:
        if block.image_id:
            block.text = pictures[block.image_id]

    source = json.loads((DATASET / f"{name}.labels.json").read_text(encoding="utf-8"))
    texts = {block.id: " ".join(block.text.split()) for block in reader.blocks}
    for label in source["labels"]:
        if (
            not label.get("missing")
            and " ".join(label["quote"].split()) not in texts[label["block"]]
        ):
            print(f"  check by eye: {label['block']} does not contain {label['quote']!r}")

    size = sum(estimate_tokens(block.text) for block in reader.blocks)
    data = {
        "name": name,
        "token_count": size,
        "blocks": [block.model_dump() for block in reader.blocks],
        "rules": source["rules"],
        "labels": source["labels"],
    }
    text = json.dumps(data, indent=1, ensure_ascii=False)
    (TARGET / f"{name}.json").write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"{name}: {len(reader.blocks)} blocks, {size} tokens, {len(source['labels'])} labels")


if __name__ == "__main__":
    results = json.loads(PICTURES.read_text(encoding="utf-8"))
    for name in DOCUMENTS:
        prepare(name, {r["image_id"]: picture_text(r) for r in results if r["document"] == name})
