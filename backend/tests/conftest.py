import io
from collections.abc import Iterator
from pathlib import Path

import docx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings that ignore the developer's .env and real data folder."""
    return Settings(_env_file=None, openrouter_api_key="test-key", data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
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
