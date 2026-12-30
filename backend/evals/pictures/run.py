"""Lets each vision model read every picture in the dataset once, and saves the answers.

It uses the app's own prompt, picture preparation and retries. OCR gives the same
result every time, so it runs once and is shared.

Run: uv run python -m evals.pictures.run [--only DOCUMENT]
"""

import argparse
import asyncio
import json
import logging
import tempfile
import time
from contextvars import ContextVar
from pathlib import Path

from PIL import Image
from pydantic import BaseModel

from app.config import Settings
from app.contracts import OcrLine, Rule, VisionReading
from app.documents.images import UnreadablePicture, open_and_save
from app.documents.ocr import read_text
from app.documents.reader import DocxReader
from app.documents.vision import describe
from app.llm import LLMClient, LLMError

DATASET = Path(__file__).parents[1] / "dataset"
RESULTS = Path(__file__).parent / "results.json"
MODELS = ["google/gemini-3.8-flash", "anthropic/claude-haiku-5.5", "meta/muse-spark-1.3"]
CALLS_AT_ONCE = 8
"""For each model."""


class Label(BaseModel):
    """A text inside a picture that the dataset marks as important."""

    quote: str
    verdict: str


class Answer(BaseModel):
    """What one model made of one picture."""

    vision: VisionReading | None = None
    error: str | None = None
    seconds: float = 0
    calls: int = 0
    """More than one if the first answer was unusable."""
    cost: float = 0


class PictureResult(BaseModel):
    document: str
    image_id: str
    labels: list[Label]
    problem: str | None = None
    """Set if the app cannot open the picture, so no reader ran."""
    ocr: list[OcrLine] = []
    answers: dict[str, Answer] = {}


current_answer: ContextVar[Answer] = ContextVar("current_answer")


class UsageLog(logging.Handler):
    """Adds the cost that LLMClient logs for each call to the answer it belongs to."""

    def emit(self, record: logging.LogRecord) -> None:
        if isinstance(record.args, tuple) and isinstance(record.args[-1], dict):
            answer = current_answer.get()
            answer.calls += 1
            answer.cost += record.args[-1].get("cost") or 0


def load_document(name: str) -> tuple[list[Rule], list[tuple[PictureResult, Image.Image | None]]]:
    """The approved rules of a document, and its pictures opened as in the app."""
    data = json.loads((DATASET / f"{name}.labels.json").read_text(encoding="utf-8"))
    rules = [
        Rule(id=rule["id"], text=rule["text"], guide=rule["guide"], approved=True)
        for rule in data["rules"]
    ]
    reader = DocxReader(DATASET / data["document"])
    reader.read()
    pictures = []
    with tempfile.TemporaryDirectory() as folder:
        for image_id, picture in reader.pictures.items():
            labels = [
                Label(**label) for label in data["labels"] if label.get("picture") == image_id
            ]
            result = PictureResult(document=name, image_id=image_id, labels=labels)
            image = None
            try:
                image, *_ = open_and_save(image_id, picture, Path(folder))
            except UnreadablePicture as exc:
                result.problem = str(exc)
            pictures.append((result, image))
    return rules, pictures


async def ask(
    image: Image.Image, rules: list[Rule], llm: LLMClient, slots: asyncio.Semaphore
) -> Answer:
    answer = Answer()
    current_answer.set(answer)
    async with slots:
        start = time.perf_counter()
        try:
            answer.vision = await describe(image, rules, llm)
        except LLMError as exc:
            answer.error = f"{type(exc).__name__}: {exc}"
        answer.seconds = round(time.perf_counter() - start, 1)
    return answer


async def run(documents: list[str], llms: dict[str, LLMClient]) -> list[PictureResult]:
    loaded = [load_document(name) for name in documents]
    results = [result for _, pictures in loaded for result, _ in pictures]
    jobs = [
        (result, image, rules) for rules, pictures in loaded for result, image in pictures if image
    ]
    for (result, _, _), lines in zip(
        jobs, await asyncio.gather(*(read_text(image) for _, image, _ in jobs)), strict=True
    ):
        result.ocr = lines
    print(f"OCR done, {len(jobs)} of {len(results)} pictures can be read", flush=True)

    async def ask_model(model: str, llm: LLMClient) -> None:
        slots = asyncio.Semaphore(CALLS_AT_ONCE)
        answers = await asyncio.gather(*(ask(image, rules, llm, slots) for _, image, rules in jobs))
        for (result, _, _), answer in zip(jobs, answers, strict=True):
            result.answers[model] = answer
        print(f"{model} done", flush=True)

    await asyncio.gather(*(ask_model(model, llm) for model, llm in llms.items()))
    return results


def save(results: list[PictureResult], path: Path = RESULTS) -> None:
    data = [result.model_dump() for result in results]
    text = json.dumps(data, indent=1, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    documents = sorted(path.name.split(".")[0] for path in DATASET.glob("*.labels.json"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=documents, metavar="DOCUMENT")
    only = parser.parse_args().only

    logger = logging.getLogger("app.llm")
    logger.setLevel(logging.INFO)
    logger.addHandler(UsageLog())
    llms = {
        model: LLMClient(Settings(vision_model=model, llm_max_concurrency=CALLS_AT_ONCE))
        for model in MODELS
    }
    path = RESULTS.with_name(f"results-{only}.json") if only else RESULTS
    save(asyncio.run(run([only] if only else documents, llms)), path)
    print(f"Saved {path}. Score it with: uv run python -m evals.pictures.score {path.name}")


if __name__ == "__main__":
    main()
