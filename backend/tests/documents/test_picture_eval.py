import pytest

from app.contracts import OcrLine, VisionReading
from evals.pictures.run import Answer, Label, PictureResult
from evals.pictures.score import OCR, find_text, lone_and_skipped, score


@pytest.mark.parametrize(
    ("quote", "text", "expected"),
    [
        ("MAX OPER DEPTH 450 M", "Max oper\ndepth 450m", "found"),
        ("Duty office 01632 960100", "Duty office | mobile | 01632 960100", "in parts"),
        ("MAX OPER DEPTH 450 M", "MAX OPER DEPTH 460 M", "missed"),
        ("$4.2M", "$42M", "missed"),
        ("Martin Ashdown", "Martin Ashton", "missed"),
    ],
)
def test_find_text(quote, text, expected):
    assert find_text(quote, text) == expected


def test_a_number_is_suspicious_when_the_other_readers_agree_against_it():
    texts = {OCR: "50 km 7", "a": "50 km 7", "b": "60 km 7"}
    assert lone_and_skipped(texts, "b") == ({"60 km"}, {"50 km"})
    assert lone_and_skipped(texts, "a") == (set(), set())
    assert lone_and_skipped({OCR: "1", "a": "2"}, "a") == (set(), set())


def test_failed_answer_counts_as_missed_unless_ocr_has_the_text():
    line = OcrLine(text="Depth 450 M", confidence=1, low_confidence=False)
    vision = VisionReading(transcription="Depth 450 M", description="", unreadable=[])
    label = Label(quote="Depth 450 M", verdict="violation")
    results = [
        PictureResult(
            document="d", image_id=image_id, labels=[label], ocr=ocr, answers={"m": answer}
        )
        for image_id, ocr, answer in [
            ("1", [line], Answer(error="refused", calls=2)),
            ("2", [], Answer(vision=vision, calls=1)),
            ("3", [], Answer(error="refused", calls=2)),
        ]
    ]
    row = score(results, "m")
    assert row["Labelled texts copied"] == "1 of 3"
    assert row["Copied by it or OCR"] == "2 of 3"
    assert row["Pictures failed"] == "2"
