"""Claude models through the official `anthropic` SDK. Loaded by `ProviderFactory` on first use."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import anthropic

from app.integrations.ai_provider import (
    AIAuthError,
    AIBadRequest,
    AINoMoney,
    AIRateLimited,
    AIRefusal,
    AIRequest,
    AIResponse,
    AITimeout,
    AIUnavailable,
    out_of_money,
)

# Models that accept the server-side refusal fallback (beta) — see Anthropic docs.
_ANTHROPIC_FALLBACK_MODELS = {
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
}
_ANTHROPIC_FALLBACK_BETA = "server-side-fallback-2026-07-01"
# `output_config.effort` is supported on Claude Opus 4.5 and on 4.6+/5.x families.
_EFFORT_MODEL_RE = re.compile(r"^claude-(?:(?:opus|sonnet|haiku|fable|mythos)-[5-9]|(?:opus|sonnet)-4-[6-9]|opus-4-5)")


@contextmanager
def _our_errors() -> Iterator[None]:
    try:
        yield
    except anthropic.APITimeoutError as exc:
        raise AITimeout(str(exc)) from exc
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        raise AIAuthError(str(exc)) from exc
    except anthropic.RateLimitError as exc:
        raise AIRateLimited(str(exc)) from exc
    except anthropic.APIStatusError as exc:
        if out_of_money(exc.status_code, str(exc)):
            raise AINoMoney(str(exc)) from exc
        if isinstance(exc, anthropic.BadRequestError | anthropic.NotFoundError | anthropic.UnprocessableEntityError):
            raise AIBadRequest(str(exc)) from exc
        raise AIUnavailable(f"status {exc.status_code}") from exc
    except anthropic.AnthropicError as exc:  # no connection, or an answer the SDK cannot read
        raise AIUnavailable(str(exc)) from exc


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        *,
        timeout: float,
        max_retries: int,
        effort: str | None,
        fallbacks: bool,
        base_url: str | None = None,
    ) -> None:
        kwargs: dict[str, Any] = {"api_key": api_key, "timeout": timeout, "max_retries": max_retries}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = anthropic.AsyncAnthropic(**kwargs)
        self._effort = effort
        self._fallbacks = fallbacks

    async def complete(self, request: AIRequest, *, model: str) -> AIResponse:
        # Sampling parameters (temperature) are rejected by current Claude models, so
        # creativity is conveyed through the prompt by AIService instead.
        params: dict[str, Any] = {
            "model": model,
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": request.messages,
        }
        if self._effort and _EFFORT_MODEL_RE.match(model):
            params["output_config"] = {"effort": self._effort}
        with _our_errors():
            if self._fallbacks and model in _ANTHROPIC_FALLBACK_MODELS:
                response = await self._client.beta.messages.create(**params, betas=[_ANTHROPIC_FALLBACK_BETA], fallbacks="default")
            else:
                response = await self._client.messages.create(**params)

        if response.stop_reason == "refusal":
            category = getattr(getattr(response, "stop_details", None), "category", None)
            raise AIRefusal(f"refusal ({category})")
        text = "".join(block.text for block in response.content if getattr(block, "type", None) == "text")
        usage = response.usage
        return AIResponse(
            text=text,
            model=getattr(response, "model", model) or model,
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
            truncated=response.stop_reason == "max_tokens",
        )

    async def list_models(self) -> list[str]:
        with _our_errors():
            return [model.id for model in (await self._client.models.list(limit=100)).data]

    async def close(self) -> None:
        await self._client.close()
