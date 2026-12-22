"""Telegram sending primitives shared by all features.

`ChatSender` sends into one chat, either as the bot itself or, when a business
connection id is given, on behalf of the connected Business account. Every call goes
through a global rate limiter and `call_with_retry`, which honours Telegram's
`retry_after` (FloodWait) up to a configured ceiling.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, TypeVar

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.types import InlineKeyboardMarkup, Message, MessageEntity

logger = logging.getLogger(__name__)

T = TypeVar("T")


class FloodWaitTooLong(Exception):
    """Telegram asked to wait longer than the configured maximum."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"flood wait {retry_after}s")
        self.retry_after = retry_after


class RateLimiter:
    """Simple async token bucket (Telegram allows ~30 messages/second per bot overall)."""

    def __init__(self, rate: float, burst: int) -> None:
        self.rate = rate
        self.capacity = float(burst)
        self.tokens = float(burst)
        self.updated = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            while True:
                now = time.monotonic()
                self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
                self.updated = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                await asyncio.sleep((1 - self.tokens) / self.rate)


GLOBAL_LIMITER = RateLimiter(rate=25.0, burst=25)


async def call_with_retry(
    factory: Callable[[], Awaitable[T]],
    *,
    max_flood_wait: float = 60,
    attempts: int = 3,
    limiter: RateLimiter | None = GLOBAL_LIMITER,
) -> T:
    """Run a Bot API call, retrying on FloodWait (within limits) and transient network errors."""
    delay = 1.0
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        if limiter is not None:
            await limiter.acquire()
        try:
            return await factory()
        except TelegramRetryAfter as exc:
            if exc.retry_after > max_flood_wait:
                raise FloodWaitTooLong(exc.retry_after) from exc
            logger.warning("FloodWait %ss (attempt %s/%s)", exc.retry_after, attempt, attempts)
            last_exc = exc
            await asyncio.sleep(exc.retry_after + 0.5)
        except (TelegramNetworkError, TelegramServerError) as exc:
            last_exc = exc
            if attempt == attempts:
                break
            logger.warning("Telegram transient error: %s (attempt %s/%s)", exc, attempt, attempts)
            await asyncio.sleep(delay)
            delay *= 2
    assert last_exc is not None
    if isinstance(last_exc, TelegramRetryAfter):
        raise FloodWaitTooLong(last_exc.retry_after) from last_exc
    raise last_exc


class ChatSender:
    """Sends into a single chat, as the bot or on behalf of a business account."""

    def __init__(
        self,
        bot: Bot,
        chat_id: int,
        business_connection_id: str | None = None,
        max_flood_wait: float = 60,
    ) -> None:
        self.bot = bot
        self.chat_id = chat_id
        self.business_connection_id = business_connection_id
        self.max_flood_wait = max_flood_wait

    @property
    def is_business(self) -> bool:
        return self.business_connection_id is not None

    def _bc(self) -> dict[str, Any]:
        return {"business_connection_id": self.business_connection_id} if self.business_connection_id else {}

    async def send_text(
        self,
        text: str,
        *,
        entities: Sequence[MessageEntity] | None = None,
        parse_mode: str | None = None,
        reply_markup: InlineKeyboardMarkup | None = None,
        max_flood_wait: float | None = None,
    ) -> Message:
        """Send plain text. User-provided text is never parsed as HTML/Markdown."""
        return await call_with_retry(
            lambda: self.bot.send_message(
                chat_id=self.chat_id,
                text=text,
                entities=list(entities) if entities else None,
                parse_mode=parse_mode,
                reply_markup=reply_markup,
                link_preview_options=None,
                **self._bc(),
            ),
            max_flood_wait=self.max_flood_wait if max_flood_wait is None else max_flood_wait,
        )

    async def send_action(self, action: str = "typing") -> None:
        await call_with_retry(
            lambda: self.bot.send_chat_action(chat_id=self.chat_id, action=action, **self._bc()),
            max_flood_wait=self.max_flood_wait,
            attempts=2,
        )

    async def edit_text(self, message_id: int, text: str, entities: Sequence[MessageEntity] | None = None) -> None:
        await call_with_retry(
            lambda: self.bot.edit_message_text(
                chat_id=self.chat_id,
                message_id=message_id,
                text=text,
                entities=list(entities) if entities else None,
                parse_mode=None,
                **self._bc(),
            ),
            max_flood_wait=self.max_flood_wait,
        )

    async def edit_caption(self, message_id: int, caption: str | None, entities: Sequence[MessageEntity] | None = None) -> None:
        await call_with_retry(
            lambda: self.bot.edit_message_caption(
                chat_id=self.chat_id,
                message_id=message_id,
                caption=caption,
                caption_entities=list(entities) if entities else None,
                parse_mode=None,
                **self._bc(),
            ),
            max_flood_wait=self.max_flood_wait,
        )

    async def send_media(
        self,
        media_type: str,
        file_id: str,
        caption: str | None = None,
        caption_entities: Sequence[MessageEntity] | None = None,
    ) -> Message:
        """Re-send media by file_id (works for files this bot has received)."""
        common: dict[str, Any] = {"chat_id": self.chat_id, **self._bc()}
        cap: dict[str, Any] = {
            "caption": caption,
            "caption_entities": list(caption_entities) if caption_entities else None,
            "parse_mode": None,
        }
        senders: dict[str, Callable[[], Awaitable[Message]]] = {
            "photo": lambda: self.bot.send_photo(photo=file_id, **common, **cap),
            "video": lambda: self.bot.send_video(video=file_id, **common, **cap),
            "animation": lambda: self.bot.send_animation(animation=file_id, **common, **cap),
            "document": lambda: self.bot.send_document(document=file_id, **common, **cap),
            "audio": lambda: self.bot.send_audio(audio=file_id, **common, **cap),
            "voice": lambda: self.bot.send_voice(voice=file_id, **common, **cap),
            "video_note": lambda: self.bot.send_video_note(video_note=file_id, **common),
            "sticker": lambda: self.bot.send_sticker(sticker=file_id, **common),
        }
        if media_type not in senders:
            raise ValueError(f"unsupported media type {media_type}")
        return await call_with_retry(senders[media_type], max_flood_wait=self.max_flood_wait)

    async def send_dice(self, emoji: str) -> Message:
        return await call_with_retry(
            lambda: self.bot.send_dice(chat_id=self.chat_id, emoji=emoji, **self._bc()), max_flood_wait=self.max_flood_wait
        )

    async def delete(self, message_ids: Sequence[int]) -> bool:
        ids = list(message_ids)
        if not ids:
            return True
        try:
            if self.business_connection_id:
                return bool(
                    await call_with_retry(
                        lambda: self.bot.delete_business_messages(
                            business_connection_id=self.business_connection_id,
                            message_ids=ids,  # type: ignore[arg-type]
                        ),
                        max_flood_wait=self.max_flood_wait,
                    )
                )
            return bool(
                await call_with_retry(
                    lambda: self.bot.delete_messages(chat_id=self.chat_id, message_ids=ids),
                    max_flood_wait=self.max_flood_wait,
                )
            )
        except (TelegramBadRequest, TelegramForbiddenError) as exc:
            logger.info("delete failed in chat %s: %s", self.chat_id, exc)
            return False


async def notify_user(
    bot: Bot,
    telegram_id: int,
    text: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
    parse_mode: str | None = "HTML",
) -> Message | None:
    """Send a service message to a user's DM with the bot; swallow 'bot blocked' errors."""
    try:
        return await call_with_retry(
            lambda: bot.send_message(chat_id=telegram_id, text=text, reply_markup=reply_markup, parse_mode=parse_mode),
            max_flood_wait=30,
        )
    except TelegramForbiddenError:
        logger.info("user %s blocked the bot or never started it", telegram_id)
    except (TelegramBadRequest, FloodWaitTooLong, TelegramNetworkError, TelegramServerError) as exc:
        logger.warning("notify_user(%s) failed: %s", telegram_id, exc)
    return None
