import asyncio
import io
import sys
from pathlib import Path

import pytest
from PIL import Image

from app.contracts import OcrLine, Rule, RuleGuide, TrickyExample, VisionReading
from app.documents import extract_document, images
from app.documents.images import read_picture, reading_text
from app.documents.ocr import read_text
from app.documents.reader import DocxReader, Picture
from app.documents.vision import TILE_SIDE, picture_parts
from app.llm import ImagePart, LLMError, LLMRefused, LLMTruncated, TextPart
from tests.documents.conftest import encoded, picture

ANSWER = VisionReading(transcription="Range 50 km", description="A label", unreadable=[])
RULE = Rule(
    text="No performance figures",
    guide=RuleGuide(
        interpretation="No numbers that show performance",
        scope="passage",
        counts=[],
        does_not_count=[],
        tricky_examples=[TrickyExample(text="It sees 77 km", violates=True, why="x")],
    ),
    approved=True,
)


class FakeLLM:
    """Gives the prepared answers in turn, then repeats the last one."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.calls: list[dict] = []

    async def complete_json(self, role, system, parts, schema, **options):
        self.calls.append({"role": role, "system": system, "parts": parts, **options})
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def ocr(monkeypatch):
    """Replaces OCR. Set `ocr.lines`, or `ocr.error` to make it fail."""

    class FakeOcr:
        lines = [OcrLine(text="Range 50 km", confidence=0.99, low_confidence=False)]
        error: Exception | None = None

        async def read(self, _image):
            if self.error:
                raise self.error
            return self.lines

    fake = FakeOcr()
    monkeypatch.setattr(images, "read_text", fake.read)
    return fake


def read(tmp_path, llm, data=None, rules=()):
    data = data if data is not None else encoded(picture("Range 50 km"))
    return asyncio.run(
        read_picture("img1", Picture(data, "image/x-emf"), tmp_path, list(rules), llm)
    )


def test_both_readers_are_kept_apart_with_their_disagreements(tmp_path, ocr):
    ocr.lines = [OcrLine(text="Range 60 km", confidence=0.7, low_confidence=True)]
    reading = read(tmp_path, FakeLLM(ANSWER)).reading
    assert reading.status == "checked"
    assert reading.ocr == ocr.lines
    assert reading.vision == ANSWER
    assert [(d.found_by, d.text) for d in reading.disagreements] == [
        ("ocr", "60 km"),
        ("vision", "50 km"),
    ]
    text = reading_text(reading)
    assert "[low confidence] Range 60 km" in text
    assert "Range 50 km" in text and "A label" in text


def test_vision_model_does_not_get_the_ocr_result_or_example_values(tmp_path, ocr):
    ocr.lines = [OcrLine(text="OCR-ONLY", confidence=1, low_confidence=False)]
    llm = FakeLLM(ANSWER)
    read(tmp_path, llm, rules=[RULE])
    (call,) = llm.calls
    sent = call["system"] + "".join(p.text for p in call["parts"] if isinstance(p, TextPart))
    assert call["role"] == "vision"
    assert RULE.text in sent and RULE.guide.interpretation in sent
    assert "OCR-ONLY" not in sent and "77 km" not in sent


@pytest.mark.parametrize("error", [LLMRefused("no"), LLMTruncated("cut")])
def test_unusable_vision_answer_is_retried_with_more_room(tmp_path, ocr, error):
    llm = FakeLLM(error, ANSWER)
    assert read(tmp_path, llm).reading.status == "checked"
    assert [call.get("max_tokens") for call in llm.calls] == [None, 48_000]


def test_failed_vision_model_keeps_ocr(tmp_path, ocr):
    reading = read(tmp_path, FakeLLM(LLMRefused("declined"))).reading
    assert (reading.status, reading.ocr, reading.vision) == ("partly_checked", ocr.lines, None)
    assert reading.problems == ["The vision model failed: declined"]
    assert reading.disagreements == []


def test_failed_ocr_keeps_the_vision_model(tmp_path, ocr):
    ocr.error = RuntimeError("boom")
    reading = read(tmp_path, FakeLLM(ANSWER)).reading
    assert (reading.status, reading.ocr, reading.vision) == ("partly_checked", None, ANSWER)
    assert reading.problems == ["OCR failed: RuntimeError"]


def test_both_failed_is_not_checked(tmp_path, ocr):
    ocr.error = RuntimeError("boom")
    reading = read(tmp_path, FakeLLM(LLMError("offline"))).reading
    assert reading.status == "not_checked"
    assert len(reading.problems) == 2


def test_picture_without_text_is_checked(tmp_path, ocr):
    ocr.lines = []
    answer = ANSWER.model_copy(update={"transcription": ""})
    assert read(tmp_path, FakeLLM(answer)).reading.status == "checked"


EMF = b"\x01\x00\x00\x00" + b"\x00" * 36 + b" EMF" + b"\x00" * 60


@pytest.mark.parametrize("data", [EMF, b"<svg/>", encoded(picture("A"))[:200]])
def test_unsupported_or_damaged_picture_is_not_checked(tmp_path, ocr, data):
    llm = FakeLLM(ANSWER)
    image = read(tmp_path, llm, data)
    assert image.reading.status == "not_checked"
    assert image.reading.problems
    assert llm.calls == []
    assert (tmp_path / image.filename).read_bytes() == data


def test_bmp_is_converted_so_that_it_can_be_read_and_shown(tmp_path, ocr):
    image = read(tmp_path, FakeLLM(ANSWER), encoded(picture("A"), "BMP"))
    assert (image.reading.status, image.media_type) == ("checked", "image/png")
    assert Image.open(tmp_path / image.filename).format == "PNG"


def test_emf_drawing_is_read_on_windows_and_reported_elsewhere(tmp_path, ocr, monkeypatch):
    reader = DocxReader(Path(__file__).parents[2] / "evals/dataset/systems-engineering-plan.docx")
    reader.read()
    drawing = reader.pictures["img14"].data
    if sys.platform == "win32":
        image = read(tmp_path, FakeLLM(ANSWER), drawing)
        assert (image.reading.status, image.media_type) == ("checked", "image/png")
        assert Image.open(tmp_path / image.filename).width == 1953

    monkeypatch.setattr(images.sys, "platform", "linux")
    reading = read(tmp_path, FakeLLM(ANSWER), drawing).reading
    assert reading.status == "not_checked"
    assert "only be read on Windows" in reading.problems[0]


def test_only_the_first_page_being_read_is_not_hidden(tmp_path, ocr):
    buffer = io.BytesIO()
    picture("A").save(buffer, "TIFF", save_all=True, append_images=[picture("B")])
    reading = read(tmp_path, FakeLLM(ANSWER), buffer.getvalue()).reading
    assert reading.status == "partly_checked"
    assert "first of its 2" in reading.problems[0]


@pytest.mark.parametrize("ink", ["black", "white"])
def test_text_on_a_transparent_background_stays_visible(ink):
    flat = images._flatten(picture("50 km", mode="RGBA", back=(0, 0, 0, 0), ink=ink))
    darkest, brightest = flat.convert("L").getextrema()
    assert (darkest, brightest) == (0, 255)


def test_small_picture_is_sent_unchanged():
    image = picture("A", size=(1500, 1500))
    (part,) = picture_parts(image)
    assert Image.open(io.BytesIO(part.data)).size == image.size


@pytest.mark.parametrize("size", [(5000, 3500), (300, 6000), (1600, 900)])
def test_large_picture_is_covered_by_tiles(size):
    parts = [p for p in picture_parts(picture("A", size=size)) if isinstance(p, ImagePart)]
    sizes = [Image.open(io.BytesIO(part.data)).size for part in parts]
    assert max(map(max, sizes)) <= TILE_SIDE
    tiles = sizes[1:]  # The first one is the reduced overview.
    assert sum(w * h for w, h in tiles) >= size[0] * size[1]


def test_real_ocr_reads_text_and_its_confidence():
    (line,) = asyncio.run(read_text(picture("Range 48.5 km")))
    assert line.text == "Range 48.5 km"
    assert line.confidence > 0.9 and not line.low_confidence


def test_document_with_a_repeated_and_an_unreadable_picture(document, save, tmp_path, ocr):
    good = encoded(picture("Range 50 km"))
    document.add_picture(io.BytesIO(good))
    document.add_heading("Later", level=1)
    document.add_picture(io.BytesIO(good))
    document.add_picture(io.BytesIO(encoded(picture("B"))))
    blip = document.inline_shapes[2]._inline.graphic.graphicData.pic.blipFill.blip
    broken = document.part.related_parts[blip.embed]
    broken._blob = EMF
    llm = FakeLLM(ANSWER)
    parsed = asyncio.run(extract_document(save(document), tmp_path, "d", "a.docx", [RULE], llm))

    blocks = [b for b in parsed.blocks if b.kind == "image"]
    assert [b.image_id for b in blocks] == ["img1", "img1", "img2"]
    assert blocks[0].text == blocks[1].text and "Range 50 km" in blocks[0].text
    assert "not checked" in blocks[2].text
    assert len(llm.calls) == 1
    (warning,) = parsed.warnings
    assert "not checked" in warning.message and warning.section_path == ["Later"]
    assert parsed.token_count > 0
