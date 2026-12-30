"""Checks how provider answers and failures are read. No network is used."""

import asyncio
import json

import httpx
import pytest
from pydantic import BaseModel

from app import llm as llm_module
from app.config import Settings
from app.contracts import RuleGuide
from app.llm import (
    ImagePart,
    LLMBadOutput,
    LLMClient,
    LLMError,
    LLMNotConfigured,
    LLMRefused,
    LLMTruncated,
    TextPart,
    strict_schema,
)


class Answer(BaseModel):
    violates: bool


def completion(content='{"violates": true}', finish_reason="stop", refusal=None) -> dict:
    return {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": content, "refusal": refusal},
            }
        ],
    }


def ask(settings: Settings, replies: list[dict], parts=None) -> tuple[Answer, list[dict]]:
    """Send one question to a fake OpenRouter that returns `replies` in order."""
    requests: list[dict] = []
    queue = iter(replies)

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=next(queue))

    async def run() -> Answer:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http_client:
            client = LLMClient(settings, http_client=http_client)
            return await client.complete_json(
                "small", "system", parts or [TextPart("question")], Answer
            )

    return asyncio.run(run()), requests


def test_returns_validated_answer_and_sends_expected_request(settings):
    parts = [TextPart("document", cache=True), ImagePart(b"img", "image/png"), TextPart("rule")]
    answer, [request] = ask(settings, [completion()], parts)

    assert answer.violates is True
    assert request["model"] == settings.small_model
    assert request["provider"] == {"require_parameters": True, "data_collection": "deny"}
    assert request["response_format"]["json_schema"]["strict"] is True
    document, image, rule = request["messages"][1]["content"]
    assert document["cache_control"] == {"type": "ephemeral"}
    assert image["image_url"]["url"] == "data:image/png;base64,aW1n"
    assert "cache_control" not in rule


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        (completion(None, "content_filter"), LLMRefused),
        (completion(None, refusal="I can't help with that"), LLMRefused),
        (completion('{"viol', "length"), LLMTruncated),
        (completion('{"other": 1}'), LLMBadOutput),
        (completion(None), LLMBadOutput),
        ({"error": {"code": 402, "message": "insufficient credits"}}, LLMError),
    ],
)
def test_unusable_answers_raise(settings, reply, error):
    with pytest.raises(error):
        ask(settings, [reply])


def test_temporary_error_inside_a_200_response_is_retried(settings, monkeypatch):
    async def no_wait(_seconds):
        pass

    monkeypatch.setattr(llm_module.asyncio, "sleep", no_wait)
    busy = {"error": {"code": 503, "message": "busy"}}
    answer, requests = ask(settings, [busy, completion()])
    assert answer.violates is True
    assert len(requests) == 2


def test_missing_key_is_reported(tmp_path):
    settings = Settings(_env_file=None, openrouter_api_key="", data_dir=tmp_path)
    with pytest.raises(LLMNotConfigured):
        ask(settings, [completion()])


def test_strict_schema_requires_every_property_at_every_level():
    schema = strict_schema(RuleGuide)
    example = schema["$defs"]["TrickyExample"]
    for node in (schema, example):
        assert node["additionalProperties"] is False
        assert node["required"] == list(node["properties"])
