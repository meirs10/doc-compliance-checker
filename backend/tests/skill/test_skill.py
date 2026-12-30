"""Tests what the scripts of the Agent Skill decide. The agent itself is not involved."""

import io
import json
import subprocess
import sys
from pathlib import Path

import docx
import extract
import pytest
import report

from app.contracts import Block, ImageAsset, ImageReading, OcrLine, ParsedDocument
from sync_skill import APP, COPY, SHARED
from tests.documents.conftest import encoded, picture

RULE = report.CheckedRule(id="r1", text="No performance figures", meaning="No numbers.")


def finding(quote="50 km", block_id="b1", confidence=95) -> dict:
    return {
        "block_id": block_id,
        "quote": quote,
        "explanation": "Reveals the range.",
        "confidence": confidence,
    }


def document(*texts: str, image: ImageAsset | None = None) -> ParsedDocument:
    blocks = [Block(id=f"b{n}", kind="paragraph", text=t) for n, t in enumerate(texts, 1)]
    if image:
        text = "\n".join(line.text for line in image.reading.ocr or [])
        blocks.append(Block(id="pic", kind="image", text=text, image_id=image.id))
    return ParsedDocument(
        id="d", filename="d.docx", blocks=blocks, images=[image] if image else [], token_count=1
    )


def image(media_type="image/png") -> ImageAsset:
    lines = [OcrLine(text="Range 50 km", confidence=1, low_confidence=False)]
    return ImageAsset(
        id="img1", filename="img1.png", media_type=media_type, reading=ImageReading(ocr=lines)
    )


@pytest.fixture
def check(tmp_path: Path):
    """Writes the given answers and returns the result of the rule and what is to be fixed."""

    def run(parsed: ParsedDocument, pictures_viewed=(), **answers: list | None):
        for name, findings in {"part_01": [], "whole": [], **answers}.items():
            if findings is not None:
                answer = {"findings": {"r1": findings}, "pictures_viewed": list(pictures_viewed)}
                path = tmp_path / f"{name.replace('_', '-')}.json"
                path.write_text(json.dumps(answer), encoding="utf-8")
        judgment, to_fix = report.verify(parsed, [RULE], tmp_path)
        return judgment.results[0], to_fix

    return run


@pytest.mark.parametrize("name", SHARED)
def test_the_copy_in_the_skill_is_up_to_date(name):
    assert (COPY / name).read_bytes() == (APP / name).read_bytes(), "Run sync_skill.py"


def test_passes_when_every_part_was_answered(check):
    result, to_fix = check(document("Our radar is easy to use."))
    assert (result.outcome, to_fix) == ("passed", [])


@pytest.mark.parametrize("name", ["part_01", "whole"])
def test_an_answer_that_is_not_there_is_never_a_pass(check, name):
    result, to_fix = check(document("Our radar is easy to use."), **{name: None})
    assert result.outcome == "not_checked"
    assert name.replace("_", "-") in to_fix[0]


def test_a_rule_without_an_entry_is_never_a_pass(check, tmp_path):
    check(document("Text"))
    (tmp_path / "part-01.json").write_text('{"findings": {}}')
    judgment, to_fix = report.verify(document("Text"), [RULE], tmp_path)
    assert judgment.results[0].outcome == "not_checked"
    assert to_fix == ["part-01: no entry for rule r1."]


def test_a_misspelled_field_makes_the_answer_invalid(check):
    problem = {**finding(), "qoute": "50 km"}
    result, to_fix = check(document("It reaches 50 km."), part_01=[problem])
    assert result.outcome == "not_checked"
    assert "not valid" in to_fix[0]


def test_every_part_of_a_long_document_needs_an_answer(check):
    long_document = document(*["word " * 600] * 6)
    result, _ = check(long_document)
    assert result.outcome == "not_checked"
    assert "part-02" in result.not_checked_reason


@pytest.mark.parametrize(
    ("confidence", "outcome"), [(75, "violated"), (74, "needs_review"), (9, "passed")]
)
def test_confidence_decides_the_outcome(check, confidence, outcome):
    result, _ = check(document("It reaches 50 km."), part_01=[finding(confidence=confidence)])
    assert result.outcome == outcome


def test_a_quote_that_is_not_in_the_document_needs_review(check):
    result, to_fix = check(document("It reaches far."), part_01=[finding()])
    assert result.outcome == "needs_review"
    assert "Copy the words exactly" in to_fix[0]


def test_typography_does_not_matter_in_a_quote(check):
    parsed = document("It’s 50–60\u00a0km")
    result, to_fix = check(parsed, part_01=[finding("It's 50-60 km")])
    assert (result.outcome, to_fix) == ("violated", [])


def test_the_same_quote_from_two_answers_is_reported_once(check):
    parsed = document("It reaches 50 km.")
    result, _ = check(parsed, part_01=[finding(confidence=40)], whole=[finding(confidence=90)])
    assert [f.status for f in result.findings] == ["confirmed"]


def test_only_the_whole_document_can_show_that_something_is_missing(check):
    missing = finding(quote=None, block_id=None)
    result, to_fix = check(document("Text"), whole=[missing])
    assert (result.outcome, to_fix) == ("violated", [])
    _, to_fix = check(document("Text"), part_01=[missing])
    assert "whole.json" in to_fix[0]


def test_a_picture_the_agent_did_not_look_at_blocks_a_pass(check):
    result, to_fix = check(document("Text", image=image()))
    assert result.outcome == "not_checked"
    assert "img1.png" in to_fix[0]
    result, _ = check(document("Text", image=image()), pictures_viewed=["img1"])
    assert result.outcome == "passed"


def test_a_picture_nobody_can_open_blocks_a_pass_even_if_listed(check):
    parsed = document("Text", image=image(extract.UNREADABLE))
    result, to_fix = check(parsed, pictures_viewed=["img1"])
    assert (result.outcome, to_fix) == ("not_checked", [])


@pytest.mark.parametrize(("quote", "outcome"), [("50 km", "violated"), ("60 km", "needs_review")])
def test_a_quote_from_a_picture_is_confirmed_only_by_ocr(check, quote, outcome):
    parsed = document("Text", image=image())
    result, to_fix = check(parsed, ["img1"], part_01=[finding(quote, "pic")])
    assert (result.outcome, to_fix) == (outcome, [])


def test_document_text_cannot_break_the_report(check):
    parsed = document("a | b\n# Fake heading <script>")
    result, _ = check(parsed, part_01=[finding("a | b\n# Fake heading <script>")])
    judgment = report.Judgment(path="direct", results=[result])
    text = report.write_report(parsed, [RULE], judgment)
    assert "> a | b # Fake heading &lt;script>" in text


def test_the_scripts_run_from_another_folder(tmp_path):
    """The whole way with a real file, using only the code inside the skill."""
    parsed = docx.Document()
    parsed.add_heading("Übersicht ≤ 5", level=1)
    parsed.add_picture(io.BytesIO(encoded(picture("RANGE 50 KM"))))
    source = tmp_path / "Prüfung 1.docx"
    parsed.save(str(source))

    def run(script: str, *arguments) -> subprocess.CompletedProcess:
        command = [sys.executable, str(COPY.parent / script), *map(str, arguments)]
        return subprocess.run(command, cwd=tmp_path, capture_output=True, encoding="utf-8")

    done = run("extract.py", source.name)
    assert done.returncode == 0, done.stderr
    folder = Path(done.stdout.splitlines()[0].removeprefix("Folder: "))
    assert folder.parent == tmp_path / "compliance-checks"
    part = (folder / "part-01.md").read_text(encoding="utf-8")
    assert "Look at images/img1.png" in part
    assert "50" in part

    (folder / "rules.json").write_text(json.dumps({"rules": [RULE.model_dump()]}))
    assert run("report.py", folder).returncode == 1  # No answers yet.
    assert "Not fully checked" in (folder / "report.md").read_text(encoding="utf-8")
