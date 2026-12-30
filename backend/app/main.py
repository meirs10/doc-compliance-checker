"""HTTP API. Also serves the built frontend, so the app runs as one process."""

import asyncio
import json
import shutil
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import rules as rules_component
from app.config import REPO_ROOT, Settings
from app.contracts import CheckRun, ComponentName, ParsedDocument, Rule, RuleGuide
from app.llm import LLMClient, LLMError
from app.runner import execute_run, placeholder_components
from app.storage import Storage

UPLOAD_CHUNK_BYTES = 1024 * 1024


class AppStatus(BaseModel):
    llm_configured: bool
    placeholders: list[ComponentName]
    smart_model: str
    small_model: str
    direct_path_max_tokens: int


class RuleText(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class RuleEnabled(BaseModel):
    enabled: bool


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    storage = Storage(settings.data_dir)
    llm = LLMClient(settings)
    tasks: set[asyncio.Task[None]] = set()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        for run in storage.list(CheckRun):
            if run.status not in ("done", "failed"):
                run.status, run.error = "failed", "The server stopped during this check."
                storage.save(run.id, run)
        yield

    app = FastAPI(title="Doc Compliance Checker", lifespan=lifespan)

    def find_rule(rule_id: str) -> Rule:
        rule = storage.get(Rule, rule_id)
        if rule is None:
            raise HTTPException(404, "Rule not found")
        return rule

    @app.get("/api/status")
    def get_status() -> AppStatus:
        return AppStatus(
            llm_configured=llm.configured,
            placeholders=placeholder_components(),
            smart_model=settings.smart_model,
            small_model=settings.small_model,
            direct_path_max_tokens=settings.direct_path_max_tokens,
        )

    @app.get("/api/rules")
    def list_rules() -> list[Rule]:
        return storage.list(Rule)

    @app.post("/api/rules", status_code=201)
    def create_rule(body: RuleText) -> Rule:
        rule = Rule(text=body.text.strip())
        storage.save(rule.id, rule)
        return rule

    @app.post("/api/rules/refine")
    async def refine_rules() -> list[Rule]:
        """Suggest a clearer wording for all rules that have none yet, in one LLM call."""
        waiting = [rule for rule in storage.list(Rule) if rule.guide is None]
        if waiting:
            try:
                guides = await rules_component.refine_rules([rule.text for rule in waiting], llm)
            except LLMError as exc:
                raise HTTPException(502, str(exc)) from exc
            for old, guide in zip(waiting, guides, strict=True):
                # The user may have approved or deleted the rule during the call.
                rule = storage.get(Rule, old.id)
                if rule and rule.guide is None:
                    storage.save(rule.id, rule.model_copy(update={"guide": guide}))
        return storage.list(Rule)

    @app.post("/api/rules/{rule_id}/approve")
    def approve_rule(rule_id: str, guide: RuleGuide) -> Rule:
        """Approve the guide as sent, including the user's edits."""
        rule = find_rule(rule_id).model_copy(update={"guide": guide, "approved": True})
        storage.save(rule.id, rule)
        return rule

    @app.patch("/api/rules/{rule_id}")
    def set_rule_enabled(rule_id: str, body: RuleEnabled) -> Rule:
        rule = find_rule(rule_id).model_copy(update={"enabled": body.enabled})
        storage.save(rule.id, rule)
        return rule

    @app.delete("/api/rules/{rule_id}", status_code=204)
    def delete_rule(rule_id: str) -> None:
        storage.delete(Rule, find_rule(rule_id).id)

    @app.post("/api/runs", status_code=202)
    async def start_run(file: UploadFile) -> CheckRun:
        """Upload a DOCX and check it against every approved, enabled rule."""
        filename = Path(file.filename or "").name
        if not filename.lower().endswith(".docx"):
            raise HTTPException(400, "Only .docx files are supported")
        rules = [rule for rule in storage.list(Rule) if rule.approved and rule.enabled]
        if not rules:
            raise HTTPException(400, "Approve and enable at least one rule first")

        run = CheckRun(filename=filename, rules=rules, placeholders=placeholder_components())
        source = storage.source_path(run.id)
        try:
            await _save_upload(file, source, settings.max_upload_mb)
        except HTTPException:
            shutil.rmtree(source.parent)
            raise
        storage.save(run.id, run)

        task = asyncio.create_task(execute_run(run, storage, llm, settings))
        tasks.add(task)  # asyncio keeps only weak references to tasks
        task.add_done_callback(tasks.discard)
        return run

    @app.get("/api/runs")
    def list_runs() -> list[CheckRun]:
        return storage.list(CheckRun)[::-1]

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> CheckRun:
        run = storage.get(CheckRun, run_id)
        if run is None:
            raise HTTPException(404, "Run not found")
        return run

    @app.get("/api/runs/{run_id}/document")
    def get_document(run_id: str) -> ParsedDocument:
        document = storage.get(ParsedDocument, run_id)
        if document is None:
            raise HTTPException(404, "Document not found")
        return document

    @app.get("/api/runs/{run_id}/images/{image_id}", response_class=FileResponse)
    def get_image(run_id: str, image_id: str) -> FileResponse:
        image = next((i for i in get_document(run_id).images if i.id == image_id), None)
        if image is None:
            raise HTTPException(404, "Image not found")
        path = storage.images_dir(run_id) / Path(image.filename).name
        return FileResponse(path, media_type=image.media_type)

    frontend = REPO_ROOT / "frontend" / "dist"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True))
    return app


async def _save_upload(file: UploadFile, target: Path, max_mb: int) -> None:
    size = 0
    with target.open("wb") as out:
        while chunk := await file.read(UPLOAD_CHUNK_BYTES):
            if size == 0 and not chunk.startswith(b"PK"):
                raise HTTPException(400, "This is not a valid .docx file")
            size += len(chunk)
            if size > max_mb * 1024 * 1024:
                raise HTTPException(413, f"The file is larger than {max_mb} MB")
            out.write(chunk)
    if size == 0:
        raise HTTPException(400, "The file is empty")


def write_openapi(path: Path) -> None:
    """Save the API schema that the frontend types are generated from."""
    schema = json.dumps(create_app().openapi(), indent=2) + "\n"
    path.write_text(schema, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write_openapi(Path(sys.argv[1]))
