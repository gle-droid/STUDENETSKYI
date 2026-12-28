"""The OpenAI-style provider against odd, slow and failing servers; the cache of provider clients."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys

import anthropic
import httpx
import httpx2
import pytest

from app.config import BASE_DIR
from app.integrations.ai_provider import (
    HOSTED_OPENAI_STYLE,
    AIAuthError,
    AIBadRequest,
    AIRateLimited,
    AIRefusal,
    AIRequest,
    AITimeout,
    AIUnavailable,
    OpenAICompatibleProvider,
    ProviderFactory,
    ProviderSpec,
)
from app.integrations.anthropic_provider import AnthropicProvider

REQUEST = AIRequest(system="s", messages=[{"role": "user", "content": "hi"}], max_tokens=50, temperature=0.9)


def answer(content: object = "ok", **fields: object) -> dict[str, object]:
    return {"choices": [{"message": {"content": content}, **fields}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}


class Server:
    """Answers with the given steps one after another, then repeats the last one."""

    def __init__(self, *steps: object) -> None:
        self.steps = list(steps)
        self.bodies: list[dict[str, object]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        if isinstance(step, Exception):
            raise step
        return step if isinstance(step, httpx.Response) else httpx.Response(200, json=step)

    def provider(self, max_retries: int = 2) -> OpenAICompatibleProvider:
        base, param = HOSTED_OPENAI_STYLE["openai"]
        return OpenAICompatibleProvider(
            api_key="sk-test",
            base_url=base,
            timeout=5,
            max_retries=max_retries,
            max_tokens_param=param,
            transport=httpx.MockTransport(self),
        )


@pytest.mark.parametrize("max_retries", [0, 1])
async def test_openai_provider_drops_unsupported_temperature(max_retries: int) -> None:
    refused = httpx.Response(400, json={"error": {"message": "Unsupported value: 'temperature'"}})
    server = Server(refused, answer())
    response = await server.provider(max_retries).complete(REQUEST, model="gpt-5")
    assert response.text == "ok"
    assert [("temperature" in body) for body in server.bodies] == [True, False]
    assert "max_completion_tokens" in server.bodies[-1]


@pytest.mark.parametrize(
    ("steps", "error", "requests"),
    [
        ([httpx.Response(503), httpx.Response(502), answer()], None, 3),
        ([httpx.Response(429, headers={"retry-after": "0"})], AIRateLimited, 3),
        ([httpx.Response(500)], AIUnavailable, 3),
        ([httpx.ConnectError("no route")], AIUnavailable, 3),
        ([httpx.ConnectTimeout("no route")], AIUnavailable, 3),
        ([httpx.ReadTimeout("slow model")], AITimeout, 1),
        ([httpx.Response(401)], AIAuthError, 1),
        ([httpx.Response(400, text="Please pass a valid API key")], AIAuthError, 1),
        ([httpx.Response(404, text="no such model")], AIBadRequest, 1),
    ],
)
async def test_only_temporary_failures_are_repeated(steps: list[object], error: type[Exception] | None, requests: int) -> None:
    server = Server(*steps)
    if error is None:
        assert (await server.provider().complete(REQUEST, model="m")).text == "ok"
    else:
        with pytest.raises(error):
            await server.provider().complete(REQUEST, model="m")
    assert len(server.bodies) == requests


@pytest.mark.parametrize(
    "body",
    [
        [],
        {},
        {"choices": []},
        {"choices": ["text"]},
        {"choices": [{"message": "text"}]},
        {"choices": [{"message": {"content": "ok"}}], "usage": [1]},
        {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": "many"}},
        httpx.Response(200, text="<html>gateway</html>"),
    ],
)
async def test_an_unreadable_answer_is_an_ordinary_ai_error(body: object) -> None:
    with pytest.raises(AIUnavailable):
        await Server(body).provider().complete(REQUEST, model="m")


async def test_answer_in_parts_and_blocked_answer() -> None:
    parts = [{"type": "text", "text": "раз "}, {"type": "text", "text": "два"}, {"type": "image"}, "?"]
    assert (await Server(answer(parts)).provider().complete(REQUEST, model="m")).text == "раз два"
    with pytest.raises(AIRefusal):
        await Server(answer(None, finish_reason="content_filter")).provider().complete(REQUEST, model="m")


async def test_the_factory_closes_the_client_that_was_not_used_for_the_longest_time() -> None:
    factory = ProviderFactory(
        timeout=5, max_retries=0, effort=None, anthropic_fallbacks=False, openai_max_tokens_param="max_tokens", max_cached=2
    )
    first, second = (factory.get(ProviderSpec("openai", key, None)) for key in ("one", "two"))
    assert factory.get(ProviderSpec("openai", "one", None)) is first
    factory.get(ProviderSpec("openai", "three", None))
    await asyncio.sleep(0.01)
    assert second._client.is_closed and not first._client.is_closed  # type: ignore[attr-defined]
    assert factory.get(ProviderSpec("openai", "one", None)) is first
    await factory.close()
    assert first._client.is_closed  # type: ignore[attr-defined]


# ---------------------------------------------------------------------- Claude (the official SDK)
class ClaudeServer:
    def __init__(self, answer: tuple[int, dict[str, object]] | Exception) -> None:
        self.answer = answer
        self.bodies: list[dict[str, object]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.bodies.append(json.loads(request.content))
        if isinstance(self.answer, Exception):
            raise self.answer
        return httpx2.Response(self.answer[0], json=self.answer[1])

    def provider(self) -> AnthropicProvider:
        provider = AnthropicProvider("sk-ant-test", timeout=5, max_retries=0, effort="low", fallbacks=True)
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(self))
        provider._client = anthropic.AsyncAnthropic(api_key="sk-ant-test", max_retries=0, http_client=http)
        return provider


def message(text: str = "ok", **fields: object) -> dict[str, object]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 11, "output_tokens": 3},
        **fields,
    }


def failure(kind: str) -> dict[str, object]:
    return {"type": "error", "error": {"type": kind, "message": "no"}}


async def test_claude_answers_and_its_tokens_are_counted() -> None:
    server = ClaudeServer((200, message()))
    response = await server.provider().complete(REQUEST, model="claude-opus-5-5")
    assert (response.text, response.input_tokens, response.output_tokens, response.truncated) == ("ok", 11, 3, False)
    assert "temperature" not in server.bodies[0], "current Claude models reject it"


@pytest.mark.parametrize(
    ("step", "error"),
    [
        ((401, failure("authentication_error")), AIAuthError),
        ((404, failure("not_found_error")), AIBadRequest),
        ((429, failure("rate_limit_error")), AIRateLimited),
        ((529, failure("overloaded_error")), AIUnavailable),
        (httpx2.ConnectError("no route"), AIUnavailable),
        (httpx2.ReadTimeout("slow model"), AITimeout),
        ((200, message(content=[], stop_reason="refusal")), AIRefusal),
    ],
)
async def test_every_failure_of_claude_is_an_ordinary_ai_error(
    step: tuple[int, dict[str, object]] | Exception, error: type[Exception]
) -> None:
    with pytest.raises(error):
        await ClaudeServer(step).provider().complete(REQUEST, model="claude-opus-5-5")


def test_the_claude_sdk_is_loaded_only_when_it_is_used() -> None:
    code = "import sys, app.main; sys.exit('anthropic' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], cwd=BASE_DIR, timeout=30, check=False).returncode == 0
