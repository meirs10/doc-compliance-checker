import io
from collections.abc import Iterator
from pathlib import Path

import docx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm import LLMClient, LLMNotConfigured
from app.main import create_app


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings that ignore the developer's .env and real data folder."""
    return Settings(_env_file=None, openrouter_api_key="test-key", data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """The app with an LLM that never answers, so that no test uses the network."""

    async def no_answer(*_args, **_options):
        raise LLMNotConfigured("Tests do not call an LLM.")

    monkeypatch.setattr(LLMClient, "complete_json", no_answer)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def docx_bytes() -> bytes:
    document = docx.Document()
    document.add_heading("Performance", level=1)
    document.add_paragraph("The maximum detection range is 50 km.")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
