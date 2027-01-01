"""AI service: provider/model resolution per user, quotas, retries, response post-processing.

Features (.roast, .sokrat, ...) call `generate()` with a system prompt and messages and
get clean text back, or an `AIError` subclass with a translated explanation. Nothing in a
feature depends on which provider is configured.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime

from sqlalchemy.exc import SQLAlchemyError

from app.config import AIProviderName, Settings
from app.database.database import Database
from app.database.models import AISettings
from app.database.repositories import AISettingsRepo, AIUsageRepo
from app.integrations.ai_provider import (
    KEY_PAGES,
    AIAuthError,
    AIBadRequest,
    AIBusy,
    AIEmptyResponse,
    AIError,
    AINoMoney,
    AINotConfigured,
    AIProvider,
    AIQuotaExceeded,
    AIQuotaOwnKey,
    AIRateLimited,
    AIRefusal,
    AIRequest,
    AIResponse,
    AITimeout,
    AIUnavailable,
    ProviderFactory,
    ProviderSpec,
    for_text,
)
from app.utils.crypto import SecretBox, SecretBoxError, mask_secret
from app.utils.formatting import trim_to_sentence
from app.utils.locks import KeyedLock
from app.utils.recent import RecentDict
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
# Nothing came from the model: the next one is asked, and if none answers, the request is given back to the user.
# A refusal or an empty answer is an answer: those are billed.
NOT_SPENT = (AIAuthError, AIBadRequest, AINoMoney, AIRateLimited, AITimeout, AIUnavailable)


_DATA_TAG = re.compile(r"</?\s*(chat|messages|samples|comebacks|similar|portrait|data)\b[^>]*>", re.IGNORECASE)


def quoted(text: str) -> str:
    """Other people's messages for a prompt: they cannot close the tag that marks them as data."""
    return _DATA_TAG.sub("", text)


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
    own_model: bool  # may this person choose the model
    creativity: str
    length: str
    available: bool
    requests_today: int
    tokens_today: int
    requests_a_day: int | None  # what this person may use; None: as many as they like


REST, LONGEST_REST = 60, 3600  # seconds a model out of its limit is left alone; twice as long each time in a row
OWN_KEY_REPLIES = 5  # times more automatic answers in a chat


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
        self._own_keys_limit = asyncio.Semaphore(24)  # a slow service of somebody's own does not hold up the others
        self._user_limits = KeyedLock(slots=2)
        self.patience = 20.0  # seconds for a model on the bot's key while there is another one to ask; they answer in 1-5
        self.lively_timeout = 30.0
        # By whose key it is (0: the bot's), service and model: until when it is left alone, and how many times in a row.
        self._resting: RecentDict[tuple[int, str, str], tuple[float, int]] = RecentDict(2000)
        self.told_used_up: RecentDict[int, date] = RecentDict(10_000)  # by user: the day they heard that the limit is over
        self._models: RecentDict[int, tuple[str, list[str]]] = RecentDict(500)  # by user: the service and what it has

    # ------------------------------------------------------------------ resolution
    def allowed_providers(self) -> list[str]:
        return list(self.config.ai_allowed_providers)

    async def resolve(self, user_id: int) -> ResolvedAI | None:
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get(user_id)
        default_provider = None if self.config.ai_provider is AIProviderName.NONE else self.config.ai_provider.value
        allowed = self.config.ai_allowed_providers
        own_key = self._own_key(user_id, row)
        if row and own_key:
            provider = row.provider or default_provider
            model = row.model or (self.config.ai_model if provider == default_provider else None)
            if provider and model and (provider in KEY_PAGES or provider in allowed):
                return self._resolved(row, provider, model, own_key, own=True)
        # No key of their own, or no model chosen for it yet: the bot's AI answers.
        # A provider choice that is no longer allowed (its model and key go with it) falls back to the bot's default.
        choice = row if row and not own_key and row.provider in allowed else None
        provider = (choice.provider if choice else None) or default_provider
        if not provider or provider not in allowed:
            return None
        # What the bot's owner pays for runs on the model they have chosen: anybody could name the most expensive one there is.
        model = self.config.ai_model if provider == default_provider else (choice.model if choice else None)
        if not model:
            return None
        key = None
        if self.config.ai_shared_key_enabled and provider == default_provider and self.config.ai_api_key:
            key = self.config.ai_api_key.get_secret_value()
        if provider != "openai_compatible" and not key:
            return None
        if provider == "openai_compatible" and not self.config.ai_base_url:
            return None
        return self._resolved(row, provider, model, key, own=False)

    def _own_key(self, user_id: int, row: AISettings | None) -> str | None:
        if row is None or not row.api_key_encrypted:
            return None
        try:
            return self.secrets.decrypt(row.api_key_encrypted)
        except SecretBoxError:
            logger.warning("cannot decrypt personal AI key of user %s", user_id)
            return None

    @staticmethod
    def _resolved(row: AISettings | None, provider: str, model: str, key: str | None, *, own: bool) -> ResolvedAI:
        return ResolvedAI(
            provider=provider,
            model=model,
            api_key=key,
            own_key=own,
            creativity=creativity_label(row.temperature if row else None),
            length=length_label(row.max_tokens if row else None),
        )

    async def replies_per_chat(self, user_id: int) -> int:
        """Automatic answers a day in one chat. More on one's own key: it is only their requests that are spent."""
        most = self.config.sokrat_daily_replies_per_chat
        resolved = await self.resolve(user_id)
        return most * OWN_KEY_REPLIES if resolved is not None and resolved.own_key else most

    async def is_available(self, user_id: int) -> bool:
        return await self.resolve(user_id) is not None

    # ------------------------------------------------------------------ generation
    async def generate(
        self,
        user_id: int,
        *,
        system: str,
        messages: list[dict[str, str]],
        max_chars: int | None = None,
        purpose: str = "generic",
        backups: bool = True,
        lively: bool = False,
    ) -> str:
        resolved = await self.resolve(user_id)
        if resolved is None:
            raise AINotConfigured("no provider/model/key")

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
        async with self._turn(user_id, own_key=resolved.own_key):
            day = datetime.now(UTC).date()
            await self._reserve(user_id, day, own_key=resolved.own_key)
            try:
                response, resolved = await self._answer(user_id, request, resolved, backups=backups, lively=lively)
            except NOT_SPENT:
                await self._correct_usage(user_id, day, requests=-1)
                raise
            await self._correct_usage(user_id, day, input_tokens=response.input_tokens, output_tokens=response.output_tokens)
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

    async def _answer(
        self, user_id: int, request: AIRequest, first: ResolvedAI, *, backups: bool, lively: bool
    ) -> tuple[AIResponse, ResolvedAI]:
        """The answer and who gave it: while a model is out of its limit or does not work, the next one is asked at once.

        `lively`: on the bot's key, the model that writes like a person is asked before the usual one.
        """
        chain = [first, *self._backups(first)] if backups else [first]
        slow = self._with_key(first, self.config.ai_twin_model) if lively and not first.own_key else None
        if slow is not None:
            chain = [slow, *(one for one in chain if one != slow)]
        payer = user_id if first.own_key else 0
        now = time.monotonic()
        if len(chain) > 1:
            resting = {one: self._resting.get((payer, one.provider, one.model), (0.0, 0))[0] for one in chain}
            chain = [one for one in chain if resting[one] <= now] or sorted(chain, key=lambda one: resting[one])
        overall_timeout = self.config.ai_timeout * (self.config.ai_max_retries + 1) + 10
        reason: AIError | None = None
        for one in chain:
            place = (payer, one.provider, one.model)
            provider = self.factory.get(ProviderSpec(one.provider, one.api_key, self._base_url(one)))
            attempt = request if one is chain[-1] else replace(request, retries=0)
            timeout = overall_timeout
            if one is not chain[-1] and not one.own_key:  # a model of one's own may think for as long as it needs
                timeout = self.lively_timeout if one is slow else self.patience
            try:
                try:
                    response = await asyncio.wait_for(provider.complete(attempt, model=one.model), timeout=timeout)
                except TimeoutError as exc:
                    raise AITimeout("no answer in time") from exc
            except NOT_SPENT as exc:
                reason = reason or exc
                if first.own_key and isinstance(exc, AIAuthError | AINoMoney):
                    break  # it is the same key for all of them
                if not isinstance(exc, AIBadRequest):
                    times = self._resting.get(place, (0.0, 0))[1]
                    self._resting[place] = (time.monotonic() + min(REST * 2**times, LONGEST_REST), min(times + 1, 10))
                if one is not chain[-1]:
                    logger.info("ai %s %s: %s, the next model is asked", one.provider, one.model, type(exc).__name__)
            else:
                self._resting.pop(place, None)
                return response, one
        assert reason is not None
        raise reason

    def _backups(self, first: ResolvedAI) -> list[ResolvedAI]:
        """The bot's key: every backup there is a key for. One's own key: only models of the same service, on the same key."""
        found = (self._with_key(first, backup) for backup in self.config.ai_backups)
        return [one for one in found if one is not None and one != first]

    def _with_key(self, first: ResolvedAI, name: str) -> ResolvedAI | None:
        """The model "service:model" paid for by the same side as `first`; None: there is no key for it."""
        service, _, model = name.partition(":")
        if first.own_key:
            key = first.api_key if service == first.provider else None
        else:
            key = self.config.backup_key(service)
        return replace(first, provider=service, model=model, api_key=key) if key and model else None

    @asynccontextmanager
    async def _turn(self, user_id: int, *, own_key: bool) -> AsyncIterator[None]:
        """A place among the requests being made now. Nobody queues for it longer than they would wait for an answer."""
        async with AsyncExitStack() as places:
            try:
                async with asyncio.timeout(self.config.ai_timeout):
                    # The user's own limit comes first: a burst from one person waits in their queue, not in everyone's.
                    await places.enter_async_context(self._user_limits.of(user_id))
                    await places.enter_async_context(self._own_keys_limit if own_key else self._global_limit)
            except TimeoutError as exc:
                raise AIBusy("no free place") from exc
            yield

    def _base_url(self, resolved: ResolvedAI) -> str | None:
        if resolved.provider == "openai_compatible":
            return self.config.ai_base_url
        return None

    async def _requests_a_day(self, user_id: int, own_key: bool) -> int | None:
        """How many this person may make (None: as many as they like). The limits protect the bot's own key."""
        if own_key:
            return None
        most = self.config.ai_daily_requests_per_user or None
        if self.pro is None or await self.pro.is_pro(user_id):
            return most
        free = self.config.free_ai_daily_requests
        return free if most is None else min(most, free)

    async def _reserve(self, user_id: int, day: date, *, own_key: bool) -> None:
        """Count the request before it is sent."""
        requests = await self._requests_a_day(user_id, own_key)
        if requests == 0:
            raise (AIQuotaOwnKey if self.secrets.available else AIQuotaExceeded)("AI needs Pro")
        tokens = 0 if own_key else self.config.ai_daily_tokens_per_user
        async with self.db.session() as s:
            allowed = await AIUsageRepo(s).reserve(user_id, day, requests or 0, tokens)
        if not allowed:
            raise (AIQuotaOwnKey if self.secrets.available and not own_key else AIQuotaExceeded)("daily limit")

    async def is_used_up(self, user_id: int) -> bool:
        """Nothing is left of today's requests: an answer of the AI cannot come."""
        resolved = await self.resolve(user_id)
        if resolved is None or resolved.own_key:
            return False
        most, most_tokens = await self._requests_a_day(user_id, False), self.config.ai_daily_tokens_per_user
        requests, tokens = await self.usage_today(user_id)
        return (most is not None and requests >= most) or (most_tokens > 0 and tokens >= most_tokens)

    async def _correct_usage(self, user_id: int, day: date, **changes: int) -> None:
        """The answer (or the real reason of a failure) must reach the user even if this cannot be written."""
        try:
            async with self.db.session() as s:
                await AIUsageRepo(s).add(user_id, day, **changes)
        except SQLAlchemyError:
            logger.exception("failed to correct AI usage")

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
        chosen = row.provider if row and (row.api_key_encrypted or row.provider in self.config.ai_allowed_providers) else None
        provider = chosen or default_provider
        masked = None
        if row and row.api_key_encrypted:
            try:
                masked = mask_secret(self.secrets.decrypt(row.api_key_encrypted))
            except SecretBoxError:
                masked = "????"
        own_model = masked is not None or provider is None or provider != default_provider
        model = (row.model if row and own_model else None) or (self.config.ai_model if provider == default_provider else None)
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
            own_model=own_model,
            creativity=creativity_label(row.temperature if row else None),
            length=length_label(row.max_tokens if row else None),
            available=resolved is not None,
            requests_today=requests,
            tokens_today=tokens,
            requests_a_day=await self._requests_a_day(user_id, resolved is not None and resolved.own_key),
        )

    async def set_provider(self, user_id: int, provider: str) -> None:
        if provider not in self.config.ai_allowed_providers:
            raise ValueError(provider)
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            if row.provider != provider:
                row.provider = provider
                row.model = None  # model names are provider-specific
                row.api_key_encrypted = None  # and a key is never sent to another company

    async def set_model(self, user_id: int, model: str) -> None:
        model = model.strip()
        if not is_valid_model_name(model):
            raise ValueError(model)
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            row.model = model

    def _provider(self, name: str, key: str) -> AIProvider:
        return self.factory.get(ProviderSpec(name, key, self.config.ai_base_url if name == "openai_compatible" else None))

    async def connect(self, user_id: int, provider: str, api_key: str) -> str:
        """Keep a person's own key after the service has taken it. Returns the key with its middle hidden."""
        if provider not in KEY_PAGES:
            raise ValueError(provider)
        self._check_key(api_key)
        models = await self._provider(provider, api_key.strip()).list_models()
        self._models[user_id] = (provider, for_text(models))
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            row.provider, row.model = provider, None
        return await self.set_api_key(user_id, api_key)

    async def models(self, user_id: int) -> list[str]:
        """What a person's own key may use; asked of the service once, so new models come by themselves."""
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get(user_id)
        key = self._own_key(user_id, row)
        if row is None or key is None:
            return []
        provider = row.provider or self.config.ai_provider.value
        known = self._models.get(user_id)
        if known is None or known[0] != provider:
            known = self._models[user_id] = (provider, for_text(await self._provider(provider, key).list_models()))
        return known[1]

    async def try_model(self, user_id: int, model: str) -> None:
        """Choose a model if it answers; otherwise everything stays as it was, and the reason is raised."""
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get(user_id)
            before = row.model if row else None
        await self.set_model(user_id, model)
        try:
            await self.generate(
                user_id,
                system="Reply with one word.",
                messages=[{"role": "user", "content": "ok?"}],
                max_chars=50,
                purpose="model_test",
                backups=False,
            )
        except (AIRateLimited, AIRefusal):
            return  # it is there and it works, only not at this moment
        except AIError:
            async with self.db.session() as s:
                (await AISettingsRepo(s).get_or_create(user_id)).model = before
            raise

    async def set_creativity(self, user_id: int, label: str) -> None:
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            row.temperature = CREATIVITY[label]

    async def set_length(self, user_id: int, label: str) -> None:
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            row.max_tokens = LENGTHS[label]

    def _check_key(self, api_key: str) -> None:
        if not self.secrets.available:
            raise SecretBoxError("no encryption key")
        if not re.fullmatch(r"[A-Za-z0-9._:\-]{16,256}", api_key.strip()):
            raise ValueError("invalid key format")

    async def set_api_key(self, user_id: int, api_key: str) -> str:
        api_key = api_key.strip()
        self._check_key(api_key)
        encrypted = self.secrets.encrypt(api_key)
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get_or_create(user_id)
            row.api_key_encrypted = encrypted
        return mask_secret(api_key)

    async def delete_api_key(self, user_id: int) -> None:
        async with self.db.session() as s:
            row = await AISettingsRepo(s).get(user_id)
            if row is not None:
                row.api_key_encrypted = row.provider = row.model = None

    async def reset(self, user_id: int) -> None:
        async with self.db.session() as s:
            await AISettingsRepo(s).reset(user_id)

    async def close(self) -> None:
        await self.factory.close()


_WRAPPING_QUOTES = {('"', '"'), ("«", "»"), ("“", "”")}


# Models sometimes write their thoughts or a leftover closing tag into the answer.
_THOUGHTS = re.compile(r"<(thought|think|thinking)>.*?</\1>", re.DOTALL | re.IGNORECASE)
_STRAY_TAG = re.compile(
    r"(?:\s*</(?:thought|think|thinking|chat|style|wish|code|div|p|answer|response)>)+[ \t]*$", re.MULTILINE | re.IGNORECASE
)


def clean_ai_text(text: str) -> str:
    text = _STRAY_TAG.sub("", _THOUGHTS.sub("", text or "")).strip()
    if len(text) >= 2 and (text[0], text[-1]) in _WRAPPING_QUOTES:
        opening, closing = text[0], text[-1]
        wraps_once = text.count(opening) == 2 if opening == closing else (text.count(opening) == 1 and text.count(closing) == 1)
        if wraps_once:
            text = text[1:-1].strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text
