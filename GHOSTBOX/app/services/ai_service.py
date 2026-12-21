"""AI service: provider/model resolution per user, quotas, retries, response post-processing.

Features (.roast, .sokrat, ...) call `generate()` with a system prompt and messages and
get clean text back, or an `AIError` subclass with a translated explanation. Nothing in a
feature depends on which provider is configured.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.config import AIProviderName, Settings
from app.database.database import Database
from app.database.repositories import AISettingsRepo, AIUsageRepo
from app.integrations.ai_provider import (
    AIAudioUnsupported,
    AIEmptyResponse,
    AINotConfigured,
    AIQuotaExceeded,
    AIRequest,
    AITimeout,
    ProviderFactory,
    ProviderSpec,
)
from app.utils.crypto import SecretBox, SecretBoxError, mask_secret
from app.utils.formatting import trim_to_sentence
from app.utils.validators import is_valid_model_name

logger = logging.getLogger(__name__)

CREATIVITY = {"low": 0.4, "medium": 0.8, "high": 1.1}
CREATIVITY_HINTS = {
    "low": "Стиль сдержанный и точный, без лишних метафор.",
    "medium": "Будь живым и разнообразным в формулировках.",
    "high": "Будь максимально изобретательным: неожиданные образы, сравнения и повороты.",
}
LENGTHS = {"short": 500, "medium": 1200, "long": 2500}
DEFAULT_CREATIVITY = "medium"
DEFAULT_LENGTH = "long"
AUDIO_PROVIDERS = {"gemini", "openai"}  # accept voice input through the chat API
TRANSCRIBE_TASK = "Transcribe this voice message."
TRANSCRIBE_SYSTEM = {
    "ru": (
        "Ты расшифровываешь голосовые сообщения. Запиши речь дословно, на языке оригинала, с пунктуацией и абзацами. "
        "Не добавляй комментариев, пояснений и кавычек. Неразборчивое место отметь [неразборчиво]. "
        "Если речи нет, ответь ровно: [нет речи]. "
        "Если речь длиннее примерно 40 секунд, после расшифровки добавь пустую строку и строку «Кратко: …» "
        "— суть в одном-двух предложениях на русском."
    ),
    "en": (
        "You transcribe voice messages. Write the speech verbatim, in the original language, with punctuation and paragraphs. "
        "Add no comments, explanations or quotes. Mark an unclear part as [unclear]. "
        "If there is no speech, answer exactly: [no speech]. "
        'If the speech is longer than about 40 seconds, after the transcript add an empty line and a line "Summary: …" '
        "— the gist in one or two sentences in English."
    ),
}


def creativity_label(temperature: float | None) -> str:
    if temperature is None:
        return DEFAULT_CREATIVITY
    return min(CREATIVITY, key=lambda k: abs(CREATIVITY[k] - temperature))


def length_label(max_chars: int | None) -> str:
    if max_chars is None:
        return DEFAULT_LENGTH
    return min(LENGTHS, key=lambda k: abs(LENGTHS[k] - max_chars))


@dataclass(frozen=True)
class ResolvedAI:
    provider: str
    model: str
    api_key: str | None
    own_key: bool
    creativity: str
    length: str

    @property
    def max_chars(self) -> int:
        return LENGTHS[self.length]


@dataclass(frozen=True)
class AIView:
    provider: str | None
    model: str | None
    key_state: str  # own / shared / none
    key_masked: str | None
    creativity: str
    length: str
    available: bool
    requests_today: int
    tokens_today: int


class AIService:
    def __init__(self, db: Database, config: Settings, secrets: SecretBox, factory: ProviderFactory | None = None):
        self.db = db
        self.config = config
        self.secrets = secrets
        self.factory = factory or ProviderFactory(
            timeout=config.ai_timeout,
            max_retries=config.ai_max_retries,
            effort=config.ai_effort,
            anthropic_fallbacks=config.ai_anthropic_fallbacks,
            openai_max_tokens_param=config.ai_openai_max_tokens_param,
        )
        self.pro = None  # ProService, set by the container: free users get fewer shared-key requests
        self._global_limit = asyncio.Semaphore(8)
        self._user_limits: dict[int, asyncio.Semaphore] = {}

    # ------------------------------------------------------------------ resolution
    def allowed_providers(self) -> list[str]:
        return list(self.config.ai_allowed_providers)

    async def resolve(self, user_id: int) -> ResolvedAI | None:
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get(user_id)
        default_provider = None if self.config.ai_provider is AIProviderName.NONE else self.config.ai_provider.value
        allowed = self.config.ai_allowed_providers
        # A provider choice that is no longer allowed (its model and key go with it) falls back to the bot's default.
        choice = row if row and (not row.provider or row.provider in allowed) else None
        provider = (choice.provider if choice and choice.provider else None) or default_provider
        if not provider or provider not in allowed:
            return None
        model = choice.model if choice and choice.model else None
        if model is None and provider == default_provider:
            model = self.config.ai_model
        if not model:
            return None
        own_key: str | None = None
        if choice and choice.api_key_encrypted:
            try:
                own_key = self.secrets.decrypt(choice.api_key_encrypted)
            except SecretBoxError:
                logger.warning("cannot decrypt personal AI key of user %s", user_id)
        key = own_key
        if key is None and self.config.ai_shared_key_enabled and provider == default_provider and self.config.ai_api_key:
            key = self.config.ai_api_key.get_secret_value()
        if provider in ("anthropic", "openai", "gemini") and not key:
            return None
        if provider == "openai_compatible" and not self.config.ai_base_url:
            return None
        return ResolvedAI(
            provider=provider,
            model=model,
            api_key=key,
            own_key=own_key is not None,
            creativity=creativity_label(row.temperature if row else None),
            length=length_label(row.max_tokens if row else None),
        )

    async def is_available(self, user_id: int) -> bool:
        return await self.resolve(user_id) is not None

    # ------------------------------------------------------------------ generation
    async def generate(
        self,
        user_id: int,
        *,
        system: str,
        messages: list[dict[str, Any]],
        max_chars: int | None = None,
        purpose: str = "generic",
    ) -> str:
        resolved = await self.resolve(user_id)
        if resolved is None:
            raise AINotConfigured("no provider/model/key")
        if not resolved.own_key:
            await self._check_quota(user_id, shared=not resolved.own_key)

        limit = min(max_chars or resolved.max_chars, self.config.max_message_length)
        system_prompt = system
        if resolved.provider == "anthropic":
            system_prompt = f"{system}\n\n{CREATIVITY_HINTS[resolved.creativity]}"
        request = AIRequest(
            system=system_prompt,
            messages=messages,
            max_tokens=self.config.ai_max_tokens,
            temperature=CREATIVITY[resolved.creativity] if resolved.provider != "anthropic" else None,
        )
        provider = self.factory.get(ProviderSpec(resolved.provider, resolved.api_key, self._base_url(resolved)))
        semaphore = self._user_limits.setdefault(user_id, asyncio.Semaphore(2))
        overall_timeout = self.config.ai_timeout * (self.config.ai_max_retries + 1) + 10
        async with self._global_limit, semaphore:
            try:
                response = await asyncio.wait_for(provider.complete(request, model=resolved.model), timeout=overall_timeout)
            except TimeoutError as exc:
                raise AITimeout("overall timeout") from exc
        await self._record_usage(user_id, response.input_tokens, response.output_tokens)
        logger.info(
            "ai purpose=%s user=%s provider=%s model=%s in=%s out=%s truncated=%s",
            purpose,
            user_id,
            resolved.provider,
            response.model,
            response.input_tokens,
            response.output_tokens,
            response.truncated,
        )
        text = clean_ai_text(response.text)
        if not text:
            raise AIEmptyResponse("empty")
        text, _ = trim_to_sentence(text, limit)
        return text

    async def transcribe(self, user_id: int, wav: bytes, lang: str) -> str:
        """Speech to text for a voice message (WAV). Only providers that accept audio input can do it."""
        resolved = await self.resolve(user_id)
        if resolved is None:
            raise AINotConfigured("no provider/model/key")
        if resolved.provider not in AUDIO_PROVIDERS:
            raise AIAudioUnsupported(resolved.provider)
        audio_part = {"type": "input_audio", "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"}}
        content = [{"type": "text", "text": TRANSCRIBE_TASK}, audio_part]
        return await self.generate(
            user_id,
            system=TRANSCRIBE_SYSTEM[lang if lang in TRANSCRIBE_SYSTEM else "ru"],
            messages=[{"role": "user", "content": content}],
            max_chars=self.config.max_message_length,
            purpose="transcribe",
        )

    def _base_url(self, resolved: ResolvedAI) -> str | None:
        if resolved.provider == "openai_compatible":
            return self.config.ai_base_url
        return None

    async def _check_quota(self, user_id: int, shared: bool = True) -> None:
        today = datetime.now(UTC).date()
        async with self.db.session() as s:
            usage = await AIUsageRepo(s).get(user_id, today)
        if usage is None:
            return
        limit = self.config.ai_daily_requests_per_user
        if shared and self.pro is not None and not await self.pro.is_pro(user_id):
            limit = min(limit, self.config.free_ai_daily_requests) if limit else self.config.free_ai_daily_requests
        if limit and usage.requests >= limit:
            raise AIQuotaExceeded("requests")
        tokens = usage.input_tokens + usage.output_tokens
        if self.config.ai_daily_tokens_per_user and tokens >= self.config.ai_daily_tokens_per_user:
            raise AIQuotaExceeded("tokens")

    async def _record_usage(self, user_id: int, input_tokens: int, output_tokens: int) -> None:
        try:
            async with self.db.session() as s:
                await AIUsageRepo(s).add(user_id, datetime.now(UTC).date(), input_tokens, output_tokens)
        except Exception:
            logger.exception("failed to record AI usage")

    async def usage_today(self, user_id: int) -> tuple[int, int]:
        async with self.db.session() as s:
            usage = await AIUsageRepo(s).get(user_id, datetime.now(UTC).date())
        if usage is None:
            return 0, 0
        return usage.requests, usage.input_tokens + usage.output_tokens

    # ------------------------------------------------------------------ settings
    async def view(self, user_id: int) -> AIView:
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get(user_id)
        resolved = await self.resolve(user_id)
        default_provider = None if self.config.ai_provider is AIProviderName.NONE else self.config.ai_provider.value
        provider = (row.provider if row and row.provider else None) or default_provider
        model = (row.model if row and row.model else None) or (self.config.ai_model if provider == default_provider else None)
        masked = None
        if row and row.api_key_encrypted:
            try:
                masked = mask_secret(self.secrets.decrypt(row.api_key_encrypted))
            except SecretBoxError:
                masked = "????"
        if masked:
            key_state = "own"
        elif resolved is not None and resolved.api_key:
            key_state = "shared"
        elif resolved is not None:
            key_state = "shared"  # keyless OpenAI-compatible endpoint
        else:
            key_state = "none"
        requests, tokens = await self.usage_today(user_id)
        return AIView(
            provider=provider,
            model=model,
            key_state=key_state,
            key_masked=masked,
            creativity=creativity_label(row.temperature if row else None),
            length=length_label(row.max_tokens if row else None),
            available=resolved is not None,
            requests_today=requests,
            tokens_today=tokens,
        )

    async def set_provider(self, user_id: int, provider: str) -> None:
        if provider not in self.config.ai_allowed_providers:
            raise ValueError(provider)
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            if row.provider != provider:
                row.provider = provider
                row.model = None  # model names are provider-specific

    async def set_model(self, user_id: int, model: str) -> None:
        model = model.strip()
        if not is_valid_model_name(model):
            raise ValueError(model)
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            row.model = model

    async def set_creativity(self, user_id: int, label: str) -> None:
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            row.temperature = CREATIVITY[label]

    async def set_length(self, user_id: int, label: str) -> None:
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            row.max_tokens = LENGTHS[label]

    async def set_api_key(self, user_id: int, api_key: str) -> str:
        api_key = api_key.strip()
        if not self.secrets.available:
            raise SecretBoxError("no encryption key")
        if not re.fullmatch(r"[A-Za-z0-9._:\-]{16,256}", api_key):
            raise ValueError("invalid key format")
        encrypted = self.secrets.encrypt(api_key)
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            row.api_key_encrypted = encrypted
        return mask_secret(api_key)

    async def delete_api_key(self, user_id: int) -> None:
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get(user_id)
            if row is not None:
                row.api_key_encrypted = None

    async def reset(self, user_id: int) -> None:
        async with self.db.session() as s:
            await AISettingsRepo(s).reset(user_id)

    async def close(self) -> None:
        await self.factory.close()


_WRAPPING_QUOTES = {('"', '"'), ("«", "»"), ("“", "”")}


def clean_ai_text(text: str) -> str:
    text = (text or "").strip()
    if len(text) >= 2 and (text[0], text[-1]) in _WRAPPING_QUOTES:
        opening, closing = text[0], text[-1]
        wraps_once = text.count(opening) == 2 if opening == closing else (text.count(opening) == 1 and text.count(closing) == 1)
        if wraps_once:
            text = text[1:-1].strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text
