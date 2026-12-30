"""The only module that talks to the LLM provider (OpenRouter).

Every call returns a validated Pydantic object or raises an LLMError, so a
component can never mistake a failed call for "no violations found".
"""

import asyncio
import base64
import logging
from dataclasses import dataclass
from typing import Any, Literal

import openai
from pydantic import BaseModel, ValidationError

from app.config import Settings

log = logging.getLogger(__name__)

ModelRole = Literal["smart", "small", "vision", "rules"]
Effort = Literal["low", "medium", "high", "xhigh", "max"]

RETRYABLE_CODES = {408, 429, 502, 503}
ATTEMPTS = 3


class LLMError(Exception):
    """The call produced no usable answer."""


class LLMNotConfigured(LLMError):
    """No API key is set."""


class LLMRefused(LLMError):
    """The model or a safety filter declined to answer."""


class LLMTruncated(LLMError):
    """The answer hit max_tokens. Retry with less input or a higher limit."""


class LLMBadOutput(LLMError):
    """The answer did not match the requested schema."""


@dataclass(frozen=True)
class TextPart:
    text: str
    cache: bool = False
    """Cache the prompt up to and including this part. Put shared text, such as
    the document, first and whatever varies, such as the rule, after it."""


@dataclass(frozen=True)
class ImagePart:
    data: bytes
    media_type: str


class LLMClient:
    def __init__(self, settings: Settings, http_client: Any = None) -> None:
        key = settings.openrouter_api_key.get_secret_value()
        self.configured = bool(key)
        self._models: dict[ModelRole, str] = {
            "smart": settings.smart_model,
            "small": settings.small_model,
            "vision": settings.vision_model,
            "rules": settings.rules_model,
        }
        self._data_collection = settings.openrouter_data_collection
        self._slots = asyncio.Semaphore(settings.llm_max_concurrency)
        self._client = openai.AsyncOpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=key or "not-set",
            max_retries=ATTEMPTS - 1,
            http_client=http_client,
        )

    async def complete_json[T: BaseModel](
        self,
        role: ModelRole,
        system: str,
        parts: list[TextPart | ImagePart],
        schema: type[T],
        *,
        max_tokens: int = 16_000,
        effort: Effort | None = None,
    ) -> T:
        """Ask one question and return the answer as a `schema` object."""
        if not self.configured:
            raise LLMNotConfigured("OPENROUTER_API_KEY is not set. Add it to the .env file.")

        extra_body: dict[str, Any] = {
            "provider": {"require_parameters": True, "data_collection": self._data_collection}
        }
        if effort:
            extra_body["reasoning"] = {"effort": effort}

        request: dict[str, Any] = {
            "model": self._models[role],
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": [_to_content(part) for part in parts]},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": strict_schema(schema),
                },
            },
            "extra_body": extra_body,
        }
        async with self._slots:
            choice = await self._send(request)
        return _read_answer(choice, schema)

    async def _send(self, request: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                response = await self._client.chat.completions.create(**request)
            except openai.APIStatusError as exc:
                raise LLMError(f"OpenRouter HTTP {exc.status_code}: {exc.message}") from exc
            except openai.APIConnectionError as exc:
                raise LLMError("Could not reach OpenRouter.") from exc

            # OpenRouter can report a failure inside an HTTP 200 response.
            body = response.model_dump()
            choice = (body.get("choices") or [{}])[0]
            error = body.get("error") or choice.get("error")
            if not error:
                log.info("llm model=%s usage=%s", request["model"], body.get("usage"))
                return choice
            if error.get("code") not in RETRYABLE_CODES or attempt == ATTEMPTS:
                raise LLMError(f"OpenRouter error {error.get('code')}: {error.get('message')}")
            await asyncio.sleep(2**attempt)
        raise AssertionError("unreachable")


def _to_content(part: TextPart | ImagePart) -> dict[str, Any]:
    if isinstance(part, ImagePart):
        encoded = base64.b64encode(part.data).decode()
        return {
            "type": "image_url",
            "image_url": {"url": f"data:{part.media_type};base64,{encoded}"},
        }
    content: dict[str, Any] = {"type": "text", "text": part.text}
    if part.cache:
        content["cache_control"] = {"type": "ephemeral"}
    return content


def _read_answer[T: BaseModel](choice: dict[str, Any], schema: type[T]) -> T:
    message = choice.get("message") or {}
    finish_reason = choice.get("finish_reason")
    if message.get("refusal") or finish_reason == "content_filter":
        raise LLMRefused(message.get("refusal") or "The model declined to answer.")
    if finish_reason == "length":
        raise LLMTruncated("The answer was cut off at max_tokens.")
    if finish_reason != "stop":
        raise LLMError(f"Unexpected finish reason: {finish_reason}")
    try:
        return schema.model_validate_json(message.get("content") or "")
    except ValidationError as exc:
        raise LLMBadOutput(f"The answer did not match {schema.__name__}.") from exc


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON schema in the form strict mode needs: every property is required and
    no others are allowed."""

    def tighten(node: Any) -> Any:
        if isinstance(node, list):
            return [tighten(item) for item in node]
        if not isinstance(node, dict):
            return node
        tightened = {key: tighten(value) for key, value in node.items() if key != "default"}
        if node.get("type") == "object" and "properties" in node:
            # Rebuilt from the original so a property called "default" survives.
            properties = {name: tighten(value) for name, value in node["properties"].items()}
            tightened["properties"] = properties
            tightened["required"] = list(properties)
            tightened["additionalProperties"] = False
        return tightened

    return tighten(model.model_json_schema())
