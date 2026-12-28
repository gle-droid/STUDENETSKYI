"""AI provider adapters behind one interface.

* `AnthropicProvider` (`anthropic_provider.py`) — Claude models through the official `anthropic` SDK.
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

import httpx

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- errors
class AIError(Exception):
    key = "aierr.unavailable"


class AINotConfigured(AIError):
    key = "aierr.not_configured"


class AIQuotaExceeded(AIError):
    key = "aierr.quota"


class AIQuotaOwnKey(AIQuotaExceeded):
    """The same, when the person may go on with their own key."""

    key = "aierr.quota_own"


class AITimeout(AIError):
    key = "aierr.timeout"


class AIUnavailable(AIError):
    key = "aierr.unavailable"


class AIAuthError(AIError):
    key = "aierr.auth"


class AINoMoney(AIError):
    """The account of the key is empty."""

    key = "aierr.no_money"


class AIRateLimited(AIError):
    key = "aierr.rate_limited"


class AIBusy(AIError):
    """Too many requests of our own at once: this one has not been sent."""

    key = "aierr.busy"


class AIRefusal(AIError):
    key = "aierr.refusal"


class AIEmptyResponse(AIError):
    key = "aierr.empty"


class AIBadRequest(AIError):
    key = "aierr.bad_request"


# --------------------------------------------------------------------------- data
@dataclass(frozen=True)
class AIRequest:
    system: str
    messages: list[dict[str, str]]  # [{"role": "user"|"assistant", "content": "..."}]
    max_tokens: int
    temperature: float | None = None
    retries: int | None = None  # None: as many as the provider is set to; 0 when another model can answer at once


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

    async def list_models(self) -> list[str]: ...

    async def close(self) -> None: ...


# --------------------------------------------------------------------------- OpenAI-compatible
_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}
RETRY_DELAY = 1.0  # seconds before the second attempt, twice as long before each next one
MAX_RETRY_DELAY = 20.0


_NO_MONEY = ("insufficient_quota", "insufficient balance", "credit balance is too low")


def out_of_money(status: int, text: str) -> bool:
    return status == 402 or any(sign in text.lower() for sign in _NO_MONEY)


def _refusal(response: httpx.Response) -> AIError:
    status, text = response.status_code, response.text
    if out_of_money(status, text):
        return AINoMoney(f"status {status}")
    if status in (401, 403) or (status == 400 and "api key" in text.lower()):  # 400 is what Gemini and Grok say
        return AIAuthError(f"status {status}")
    if status == 429:
        return AIRateLimited(f"status {status}")
    if status in _RETRYABLE_STATUS:
        return AIUnavailable(f"status {status}")
    return AIBadRequest(f"status {status}: {text[:200]}")


def _unwanted(text: str, payload: dict[str, Any]) -> tuple[str, str | None] | None:
    """The setting of the request that this refusal is about, and what to call it instead."""
    text = text.lower()
    if "max_tokens" in payload and "max_completion_tokens" in text:
        return "max_tokens", "max_completion_tokens"
    if "temperature" in payload and "temperature" in text:
        return "temperature", None
    return None


def _rename(payload: dict[str, Any], name: str, instead: str | None) -> None:
    value = payload.pop(name, None)
    if instead and value is not None:
        payload[instead] = value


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
    _taken: dict[str, dict[str, str | None]] = field(init=False, default_factory=dict)  # by model: settings it wants otherwise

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
        for name, instead in self._taken.get(model, {}).items():
            _rename(payload, name, instead)

        delay = RETRY_DELAY
        retries_left = self.max_retries if request.retries is None else request.retries
        error: AIError
        while True:
            try:
                response = await self._post(payload)
            except (httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
                error = AIUnavailable(type(exc).__name__)
            except httpx.TimeoutException as exc:
                # The model is still working on it: the same question again would be paid twice and take as long.
                raise AITimeout(type(exc).__name__) from exc
            except httpx.TransportError as exc:
                error = AIUnavailable(type(exc).__name__)
            else:
                status = response.status_code
                if status == 200:
                    return self._parse(response, model)
                if status == 400 and (setting := _unwanted(response.text, payload)):
                    # The newest models take no temperature, and the limit of the answer under another name.
                    _rename(payload, *setting)
                    if len(self._taken) < 1000:
                        self._taken.setdefault(model, {})[setting[0]] = setting[1]
                    continue
                error = _refusal(response)
                if status not in _RETRYABLE_STATUS or isinstance(error, AINoMoney):
                    raise error
                retry_after = response.headers.get("retry-after")
                if retry_after and retry_after.replace(".", "", 1).isdigit():
                    delay = max(delay, min(float(retry_after), MAX_RETRY_DELAY))
            if not retries_left:
                raise error
            retries_left -= 1
            await asyncio.sleep(delay)
            delay = min(delay * 2, MAX_RETRY_DELAY)

    async def list_models(self) -> list[str]:
        """The models this key may use, as the service names them."""
        try:
            response = await self._client.get("models")
            if self.name == "openrouter" and response.status_code == 200:  # it shows the list to everybody
                key = await self._client.get("key")
                if key.status_code != 200:
                    raise _refusal(key)
        except httpx.TimeoutException as exc:
            raise AITimeout(type(exc).__name__) from exc
        except httpx.TransportError as exc:
            raise AIUnavailable(type(exc).__name__) from exc
        if response.status_code != 200:
            raise _refusal(response)
        try:
            data = response.json()
            rows = data["data"] if isinstance(data, dict) else data
            return [str(row["id"]).removeprefix("models/") for row in rows]
        except (ValueError, KeyError, TypeError) as exc:
            raise AIUnavailable("unreadable list of models") from exc

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        return await self._client.post("chat/completions", json=payload)

    @staticmethod
    def _parse(response: httpx.Response, model: str) -> AIResponse:
        try:
            data = response.json()
            choice = data["choices"][0]
            finish = choice.get("finish_reason")
            content = (choice.get("message") or {}).get("content") or ""
            if isinstance(content, list):
                content = "".join(part.get("text") or "" for part in content if isinstance(part, dict))
            usage = data.get("usage") or {}
            answer = AIResponse(
                text=str(content),
                model=str(data.get("model") or model),
                input_tokens=int(usage.get("prompt_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
                truncated=finish == "length",
            )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise AIUnavailable("malformed response") from exc
        if finish == "content_filter":
            raise AIRefusal("content_filter")
        return answer

    async def close(self) -> None:
        await self._client.aclose()


# --------------------------------------------------------------------------- factory
# Hosted providers reached through their official OpenAI-style chat-completions endpoints:
# name -> (base URL, max-tokens parameter name).
HOSTED_OPENAI_STYLE: dict[str, tuple[str, str]] = {
    "openai": ("https://api.openai.com/v1", "max_completion_tokens"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "max_tokens"),
    "deepseek": ("https://api.deepseek.com", "max_tokens"),
    "grok": ("https://api.x.ai/v1", "max_tokens"),
    "mistral": ("https://api.mistral.ai/v1", "max_tokens"),
    "groq": ("https://api.groq.com/openai/v1", "max_tokens"),
    "openrouter": ("https://openrouter.ai/api/v1", "max_tokens"),
}
# Where a person gets a key of their own. Only these addresses are ever asked: a person cannot name one.
KEY_PAGES = {
    "gemini": "https://aistudio.google.com/apikey",
    "openrouter": "https://openrouter.ai/keys",
    "openai": "https://platform.openai.com/api-keys",
    "anthropic": "https://console.anthropic.com/settings/keys",
    "deepseek": "https://platform.deepseek.com/api_keys",
    "grok": "https://console.x.ai",
    "groq": "https://console.groq.com/keys",
    "mistral": "https://console.mistral.ai/api-keys",
}
KEY_STARTS = {"sk-ant-": "anthropic", "sk-or-": "openrouter", "gsk_": "groq", "xai-": "grok", "AIza": "gemini", "sk-proj-": "openai"}


def service_of(api_key: str) -> str | None:
    """Whose key it is, if that is seen from its beginning."""
    return next((name for start, name in KEY_STARTS.items() if api_key.startswith(start)), None)


# Models that do not write texts.
_NOT_FOR_TEXT = re.compile(
    r"embed|tts|whisper|speech|audio|voice|realtime|live|transcri|voxtral|image|imagin|imagen|dall-e|banana|flux|diffusion|sora|veo|video|"
    r"lyria|music|moderation|guard|safeguard|rerank|ocr|aqa|robotics|antigravity|omni|genie|computer-use|deep-research|babbage|davinci|instruct-0914",
    re.IGNORECASE,
)


def for_text(models: list[str]) -> list[str]:
    return sorted({model for model in models if not _NOT_FOR_TEXT.search(model)}, key=str.lower)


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
        self._cache: dict[str, AIProvider] = {}  # the one used last is at the end
        self._closing: set[asyncio.Task[None]] = set()

    def get(self, spec: ProviderSpec) -> AIProvider:
        key = spec.cache_key()
        provider = self._cache.pop(key, None) or self._build(spec)
        self._cache[key] = provider
        if len(self._cache) > self.max_cached:
            unused = self._cache.pop(next(iter(self._cache)))
            task = asyncio.create_task(unused.close())
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)
        return provider

    def _build(self, spec: ProviderSpec) -> AIProvider:
        if spec.name == "anthropic":
            if not spec.api_key:
                raise AINotConfigured("anthropic requires an API key")
            # The SDK takes 50 MB of memory and a second to load: only a bot that uses Claude pays for it.
            from app.integrations.anthropic_provider import AnthropicProvider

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
