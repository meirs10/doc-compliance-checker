import json
import time
from pathlib import Path

import pytest

from app import runner
from app.config import REPO_ROOT
from app.contracts import CheckRun, ImageAsset, ImageReading, Judgment, ParsedDocument, RuleResult
from app.main import create_app
from app.storage import Storage

GUIDE = {
    "interpretation": "No numbers that reveal performance",
    "scope": "passage",
    "counts": ["ranges"],
    "does_not_count": ["dates"],
    "tricky_examples": [],
}


def add_approved_rule(client, text="No performance figures") -> dict:
    rule = client.post("/api/rules", json={"text": text}).json()
    return client.post(f"/api/rules/{rule['id']}/approve", json=GUIDE).json()


def upload(client, content: bytes, name="spec.docx"):
    return client.post("/api/runs", files={"file": (name, content)})


def wait_until_finished(client, run_id: str) -> dict:
    for _ in range(100):
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] in ("done", "failed"):
            return run
        time.sleep(0.02)
    raise AssertionError("the run did not finish")


def test_refined_rule_needs_approval_again(client):
    rule = add_approved_rule(client)
    assert rule["approved"] and rule["guide"] == GUIDE

    refined = client.post(f"/api/rules/{rule['id']}/refine").json()
    assert refined["guide"] != GUIDE
    assert refined["approved"] is False


def test_run_uses_only_approved_and_enabled_rules(client, docx_bytes):
    used = add_approved_rule(client, "used")
    disabled = add_approved_rule(client, "disabled")
    client.patch(f"/api/rules/{disabled['id']}", json={"enabled": False})
    client.post("/api/rules", json={"text": "draft"})

    run = upload(client, docx_bytes).json()
    assert [rule["id"] for rule in run["rules"]] == [used["id"]]


def test_run_finishes_with_document_and_result(client, docx_bytes):
    rule = add_approved_rule(client)
    run = wait_until_finished(client, upload(client, docx_bytes).json()["id"])

    assert run["status"] == "done", run["error"]
    assert [result["rule_id"] for result in run["judgment"]["results"]] == [rule["id"]]
    assert client.get(f"/api/runs/{run['id']}/document").json()["blocks"]


def test_run_keeps_its_rules_after_a_rule_is_deleted(client, docx_bytes):
    rule = add_approved_rule(client)
    run_id = upload(client, docx_bytes).json()["id"]
    wait_until_finished(client, run_id)
    assert client.delete(f"/api/rules/{rule['id']}").status_code == 204
    assert client.get(f"/api/runs/{run_id}").json()["rules"][0]["text"] == rule["text"]


def test_component_failure_marks_the_run_failed(client, docx_bytes, monkeypatch):
    async def broken(*_args):
        raise RuntimeError("cannot read this file")

    monkeypatch.setattr(runner.documents, "extract_document", broken)
    add_approved_rule(client)
    run = wait_until_finished(client, upload(client, docx_bytes).json()["id"])
    assert (run["status"], run["error"]) == ("failed", "cannot read this file")


def test_rule_left_out_by_the_judge_shows_as_not_checked(client, docx_bytes, monkeypatch):
    async def forgetful(*_args):
        return Judgment(path="direct", results=[])

    monkeypatch.setattr(runner.judging, "judge_document", forgetful)
    add_approved_rule(client)
    run = wait_until_finished(client, upload(client, docx_bytes).json()["id"])
    assert run["judgment"]["results"][0]["outcome"] == "not_checked"


def test_no_rule_passes_when_a_picture_could_not_be_read(client, docx_bytes, monkeypatch):
    async def extract(_source, _images_dir, document_id, filename, _rules, _llm):
        image = ImageAsset(id="i1", filename="i1.emf", media_type="x", reading=ImageReading())
        return ParsedDocument(
            id=document_id, filename=filename, blocks=[], images=[image], token_count=0
        )

    async def nothing_found(_document, rules, *_args):
        results = [RuleResult.from_findings(rule.id, []) for rule in rules]
        return Judgment(path="direct", results=results)

    monkeypatch.setattr(runner.documents, "extract_document", extract)
    monkeypatch.setattr(runner.judging, "judge_document", nothing_found)
    add_approved_rule(client)
    run = wait_until_finished(client, upload(client, docx_bytes).json()["id"])
    result = run["judgment"]["results"][0]
    assert result["outcome"] == "not_checked"
    assert "could not be read" in result["not_checked_reason"]


@pytest.mark.parametrize(
    ("name", "content"),
    [("notes.txt", b"PK"), ("fake.docx", b"plain text"), ("empty.docx", b"")],
)
def test_bad_upload_is_rejected_and_leaves_nothing_behind(client, settings, name, content):
    add_approved_rule(client)
    assert upload(client, content, name).status_code == 400
    assert client.get("/api/runs").json() == []
    assert not list(settings.data_dir.glob("runs/*"))


def test_run_needs_an_approved_rule(client, docx_bytes):
    client.post("/api/rules", json={"text": "draft"})
    assert upload(client, docx_bytes).status_code == 400


def test_run_interrupted_by_a_restart_is_marked_failed(settings):
    from fastapi.testclient import TestClient

    run = CheckRun(filename="a.docx", rules=[], status="judging")
    Storage(settings.data_dir).save(run.id, run)
    with TestClient(create_app(settings)) as client:
        assert client.get(f"/api/runs/{run.id}").json()["status"] == "failed"


def test_committed_api_schema_is_current(settings):
    """If this fails, run `npm run types` in the frontend folder."""
    committed = json.loads(Path(REPO_ROOT / "frontend/openapi.json").read_text(encoding="utf-8"))
    assert committed == create_app(settings).openapi()
