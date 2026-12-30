"""The evaluation labels must stay true: each quote has to be in the block its label names."""

import json
from pathlib import Path

import pytest

from app.contracts import RuleGuide
from app.documents.reader import DocxReader

DATASET = Path(__file__).parents[2] / "evals" / "dataset"
LABEL_FILES = sorted(DATASET.glob("*.labels.json"))


def test_dataset_is_there() -> None:
    assert len(LABEL_FILES) == 7


@pytest.mark.parametrize("path", LABEL_FILES, ids=lambda path: path.name.split(".")[0])
def test_labels_match_the_document(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    reader = DocxReader(DATASET / data["document"])
    reader.read()
    blocks = {block.id: block for block in reader.blocks}

    for label in data["labels"]:
        if label.get("missing"):
            continue
        block = blocks[label["block"]]
        if "picture" in label:
            # The text is inside the picture, which only the OCR and vision steps read.
            assert block.image_id == label["picture"]
        else:
            assert " ".join(label["quote"].split()) in " ".join(block.text.split())


@pytest.mark.parametrize("path", LABEL_FILES, ids=lambda path: path.name.split(".")[0])
def test_expected_outcome_follows_from_the_labels(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))

    for rule in data["rules"]:
        RuleGuide(**rule["guide"])
        verdicts = {label["verdict"] for label in data["labels"] if label["rule"] == rule["id"]}
        assert rule["expected"] == ("violated" if "violation" in verdicts else "passed")
