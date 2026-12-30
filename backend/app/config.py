"""Settings, read from environment variables or the .env file in the repo root."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_data_collection: Literal["allow", "deny"] = "deny"

    smart_model: str = "anthropic/claude-opus-5.6"
    small_model: str = "anthropic/claude-haiku-5.5"
    vision_model: str = "anthropic/claude-opus-5.6"
    rules_model: str = "anthropic/claude-sonnet-5.6"

    direct_path_max_tokens: int = Field(default=10_000, gt=0)
    llm_max_concurrency: int = Field(default=4, gt=0)
    max_upload_mb: int = Field(default=100, gt=0)
    data_dir: Path = REPO_ROOT / "data"
