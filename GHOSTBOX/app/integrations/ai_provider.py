"""AI provider adapters behind one interface.

* `AnthropicProvider` — Claude models through the official `anthropic` SDK.
* `OpenAICompatibleProvider` — any `/chat/completions` endpoint (OpenAI, OpenRouter,
  Groq, DeepSeek, a local Ollama/LM Studio server, ...) over httpx.

Business logic talks only to `AIProvider.complete()` and the `AIError` hierarchy, so the
provider and model can be switched in configuration without touching features.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic
import httpx

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- errors
class AIError(Exception):
    key = "aierr.unavailable"


class AINotConfigured(AIError):
    key = "aierr.not_configured"


class AIQuotaExceeded(AIError):
    key = "aierr.quota"


class AITimeout(AIError):
    key = "aierr.timeout"


class AIUnavailable(AIError):
    key = "aierr.unavailable"


class AIAuthError(AIError):
    key = "aierr.auth"


class AIRateLimited(AIError):
    key = "aierr.rate_limited"


class AIRefusal(AIError):
    key = "aierr.refusal"


class AIEmptyResponse(AIError):
    key = "aierr.empty"


class AIBadRequest(AIError):
    key = "aierr.bad_request"


class AIAudioUnsupported(AIError):
    key = "aierr.no_audio"


# --------------------------------------------------------------------------- data
@dataclass(frozen=True)
class AIRequest:
    system: str
    messages: list[dict[str, Any]]  # [{"role": "user"|"assistant", "content": "..." or a list of parts}]
    max_tokens: int
    temperature: float | None = None


@dataclass(frozen=True)
class AIResponse:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    truncated: bool = False


class AIProvider(Protocol):
    name: str

    async def complete(self, request: AIRequest, *, model: str) -> AIResponse: ...

    async def close(self) -> None: ...


# --------------------------------------------------------------------------- Anthropic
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
        try:
            if self._fallbacks and model in _ANTHROPIC_FALLBACK_MODELS:
                response = await self._client.beta.messages.create(**params, betas=[_ANTHROPIC_FALLBACK_BETA], fallbacks="default")
            else:
                response = await self._client.messages.create(**params)
        except anthropic.APITimeoutError as exc:
            raise AITimeout(str(exc)) from exc
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise AIAuthError(str(exc)) from exc
        except anthropic.RateLimitError as exc:
            raise AIRateLimited(str(exc)) from exc
        except (anthropic.BadRequestError, anthropic.NotFoundError, anthropic.UnprocessableEntityError) as exc:
            raise AIBadRequest(str(exc)) from exc
        except anthropic.APIStatusError as exc:
            raise AIUnavailable(f"status {exc.status_code}") from exc
        except anthropic.APIConnectionError as exc:
            raise AIUnavailable(str(exc)) from exc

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

    async def close(self) -> None:
        await self._client.close()


# --------------------------------------------------------------------------- OpenAI-compatible
_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}


@dataclass
class OpenAICompatibleProvider:
    api_key: str | None
    base_url: str
    timeout: float
    max_retries: int
    max_tokens_param: str = "max_tokens"
    transport: httpx.AsyncBaseTransport | None = None
    name: str = "openai_compatible"
    _client: httpx.AsyncClient = field(init=False)

    def __post_init__(self) -> None:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        self._client = httpx.AsyncClient(
            base_url=self.base_url.rstrip("/") + "/",
            headers=headers,
            timeout=httpx.Timeout(self.timeout, connect=10.0),
            transport=self.transport,
        )

    async def complete(self, request: AIRequest, *, model: str) -> AIResponse:
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": request.system}, *request.messages],
            self.max_tokens_param: request.max_tokens,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature

        delay = 1.0
        last_error: AIError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = await self._client.post("chat/completions", json=payload)
            except httpx.TimeoutException as exc:
                last_error = AITimeout(str(exc))
            except httpx.TransportError as exc:
                last_error = AIUnavailable(str(exc))
            else:
                status = response.status_code
                if status == 200:
                    return self._parse(response, model)
                if status in (401, 403):
                    raise AIAuthError(f"status {status}")
                if status in _RETRYABLE_STATUS:
                    last_error = AIRateLimited(f"status {status}") if status == 429 else AIUnavailable(f"status {status}")
                    retry_after = response.headers.get("retry-after")
                    if retry_after and retry_after.replace(".", "", 1).isdigit():
                        delay = max(delay, min(float(retry_after), 20.0))
                elif status == 400 and "temperature" in payload and "temperature" in response.text:
                    payload.pop("temperature")  # reasoning models (e.g. gpt-5) accept only the default
                    continue
                else:
                    raise AIBadRequest(f"status {status}: {response.text[:200]}")
            if attempt < self.max_retries:
                await asyncio.sleep(delay)
                delay = min(delay * 2, 20.0)
        assert last_error is not None
        raise last_error

    @staticmethod
    def _parse(response: httpx.Response, model: str) -> AIResponse:
        try:
            data = response.json()
            choice = data["choices"][0]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIUnavailable("malformed response") from exc
        finish = choice.get("finish_reason")
        if finish == "content_filter":
            raise AIRefusal("content_filter")
        content = (choice.get("message") or {}).get("content") or ""
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        usage = data.get("usage") or {}
        return AIResponse(
            text=str(content),
            model=str(data.get("model") or model),
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            truncated=finish == "length",
        )

    async def close(self) -> None:
        await self._client.aclose()


# --------------------------------------------------------------------------- factory
# Hosted providers reached through their official OpenAI-style chat-completions endpoints:
# name -> (base URL, max-tokens parameter name).
HOSTED_OPENAI_STYLE: dict[str, tuple[str, str]] = {
    "openai": ("https://api.openai.com/v1", "max_completion_tokens"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "max_tokens"),
}


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    api_key: str | None
    base_url: str | None

    def cache_key(self) -> str:
        digest = hashlib.sha256((self.api_key or "").encode()).hexdigest()[:16]
        return f"{self.name}|{self.base_url or ''}|{digest}"


class ProviderFactory:
    """Creates and caches provider clients (one per provider/key/base_url)."""

    def __init__(
        self,
        *,
        timeout: float,
        max_retries: int,
        effort: str | None,
        anthropic_fallbacks: bool,
        openai_max_tokens_param: str,
        max_cached: int = 32,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self.effort = effort
        self.anthropic_fallbacks = anthropic_fallbacks
        self.openai_max_tokens_param = openai_max_tokens_param
        self.max_cached = max_cached
        self._cache: dict[str, AIProvider] = {}

    def get(self, spec: ProviderSpec) -> AIProvider:
        key = spec.cache_key()
        provider = self._cache.get(key)
        if provider is not None:
            return provider
        provider = self._build(spec)
        if len(self._cache) >= self.max_cached:
            old_key = next(iter(self._cache))
            old = self._cache.pop(old_key)
            asyncio.get_event_loop().create_task(old.close())
        self._cache[key] = provider
        return provider

    def _build(self, spec: ProviderSpec) -> AIProvider:
        if spec.name == "anthropic":
            if not spec.api_key:
                raise AINotConfigured("anthropic requires an API key")
            return AnthropicProvider(
                spec.api_key,
                timeout=self.timeout,
                max_retries=self.max_retries,
                effort=self.effort,
                fallbacks=self.anthropic_fallbacks,
                base_url=spec.base_url,
            )
        if spec.name == "openai_compatible":
            if not spec.base_url:
                raise AINotConfigured("openai_compatible requires AI_BASE_URL")
            return OpenAICompatibleProvider(
                api_key=spec.api_key,
                base_url=spec.base_url,
                timeout=self.timeout,
                max_retries=self.max_retries,
                max_tokens_param=self.openai_max_tokens_param,
            )
        if spec.name in HOSTED_OPENAI_STYLE:
            if not spec.api_key:
                raise AINotConfigured(f"{spec.name} requires an API key")
            base_url, tokens_param = HOSTED_OPENAI_STYLE[spec.name]
            return OpenAICompatibleProvider(
                api_key=spec.api_key,
                base_url=base_url,
                timeout=self.timeout,
                max_retries=self.max_retries,
                max_tokens_param=tokens_param,
                name=spec.name,
            )
        raise AINotConfigured(f"unknown provider {spec.name}")

    async def close(self) -> None:
        providers = list(self._cache.values())
        self._cache.clear()
        for provider in providers:
            try:
                await provider.close()
            except Exception:
                logger.debug("provider close failed", exc_info=True)
