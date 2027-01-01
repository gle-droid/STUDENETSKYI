"""Telegram sending primitives shared by all features.

`ChatSender` sends into one chat, either as the bot itself or, when a business
connection id is given, on behalf of the connected Business account. Every call goes
through a global rate limiter and `call_with_retry`, which honours Telegram's
`retry_after` (FloodWait) up to a configured ceiling.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, TypeVar, cast

import aiohttp
from aiogram import Bot
from aiogram.client.session.middlewares.base import NextRequestMiddlewareType
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramEntityTooLarge,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageCaption,
    EditMessageMedia,
    EditMessageText,
    GetFile,
    Response,
    SendAnimation,
    SendMessage,
    SendRichMessage,
    TelegramMethod,
)
from aiogram.methods.base import TelegramType
from aiogram.types import FSInputFile, InlineKeyboardMarkup, InputFile, Message, MessageEntity

from app.i18n import count, t

logger = logging.getLogger(__name__)

T = TypeVar("T")


class FloodWaitTooLong(Exception):
    """Telegram asked to wait longer than the configured maximum."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"flood wait {retry_after}s")
        self.retry_after = retry_after


# How a request made through `call_with_retry` ends when it does not succeed.
SEND_ERRORS = (TelegramAPIError, FloodWaitTooLong)
# The same request may work in a minute. (A file that is too big is a network error for aiogram, but waiting does not make it smaller.)
TEMPORARY_ERRORS = (FloodWaitTooLong, TelegramRetryAfter, TelegramNetworkError, TelegramServerError)

# Refusals of Telegram that have an explanation of their own: a part of its message -> text key.
REFUSALS = (
    ("peer_flood", "err.peer_flood"),
    ("allow_payment_required", "err.paid_messages"),
    ("supergroup", "err.need_supergroup"),
    ("not enough rights", "err.no_rights"),
    ("have no rights", "err.no_rights"),
    ("administrator rights", "err.no_rights"),
    ("chat_admin_required", "err.no_rights"),
    ("chat not found", "err.forbidden"),
    ("peer_invalid", "err.forbidden"),
    ("peer_id_invalid", "err.forbidden"),
    ("business_connection", "err.forbidden"),
    ("business connection", "err.forbidden"),
)


def lost_the_chat(exc: Exception) -> bool:
    """Telegram sometimes does not know a chat for a few seconds, e.g. every 50 messages of `.spam`, and then takes the same request."""
    return isinstance(exc, TelegramBadRequest) and "BUSINESS_PEER_INVALID" in str(exc)


def explain(lang: str, exc: Exception) -> str:
    """Why Telegram did not do it, in the user's language: its own messages are technical and always in English."""
    if isinstance(exc, FloodWaitTooLong | TelegramRetryAfter):
        if exc.retry_after > 90:
            return t(lang, "err.flood_long", time=count(lang, "minute", math.ceil(exc.retry_after / 60)))
        return t(lang, "err.flood", seconds=exc.retry_after)
    if isinstance(exc, TelegramNetworkError | TelegramServerError):
        return t(lang, "err.telegram_down")
    if isinstance(exc, TelegramForbiddenError):
        return t(lang, "err.forbidden")
    message = str(exc).lower()
    return t(lang, next((key for part, key in REFUSALS if part in message), "err.generic"))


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
UPLOAD_TIMEOUT = 600  # seconds: 50 MB need far more than the usual minute on a slow line
DOWNLOAD_TIMEOUT = 120
RETRY_DELAY = 1.0  # seconds before the second attempt after a network error, twice as long before each next one
ANSWER_FLOOD_WAIT = 5  # seconds: somebody is looking at the screen
# What people are answered with: menus, replies to commands, notices on buttons.
ANSWERS = (SendMessage, SendRichMessage, SendAnimation, EditMessageText, EditMessageCaption, EditMessageMedia, AnswerCallbackQuery)


_being_retried: ContextVar[bool] = ContextVar("being_retried", default=False)


async def _attempt(factory: Callable[[], Awaitable[T]]) -> T:
    token = _being_retried.set(True)
    try:
        return await factory()
    finally:
        _being_retried.reset(token)


async def call_with_retry(
    factory: Callable[[], Awaitable[T]],
    *,
    max_flood_wait: float = 60,
    attempts: int = 3,
    limiter: RateLimiter | None = GLOBAL_LIMITER,
) -> T:
    """Run a Bot API call, retrying on FloodWait (within limits) and transient network errors."""
    delay = RETRY_DELAY
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        if limiter is not None:
            await limiter.acquire()
        try:
            return await _attempt(factory)
        except TelegramRetryAfter as exc:
            if exc.retry_after > max_flood_wait:
                raise FloodWaitTooLong(exc.retry_after) from exc
            logger.warning("FloodWait %ss on %s (attempt %s/%s)", exc.retry_after, type(exc.method).__name__, attempt, attempts)
            last_exc = exc
            if attempt < attempts:
                await asyncio.sleep(exc.retry_after + 0.5)
        except TelegramBadRequest as exc:
            if not lost_the_chat(exc) or attempt == attempts:
                raise
            logger.info("Telegram has lost the chat for a moment (attempt %s/%s)", attempt, attempts)
            await asyncio.sleep(delay)
            delay *= 2
        except TelegramEntityTooLarge:
            raise  # a kind of network error for aiogram, but the same file will never fit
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


async def patient_answers(
    make_request: NextRequestMiddlewareType[TelegramType], bot: Bot, method: TelegramMethod[TelegramType]
) -> Response[TelegramType]:
    """Middleware for the answers that handlers send directly.

    People do not notice a short failure, and a crowd does not push the bot over the limit: then Telegram would refuse everybody.
    """
    if _being_retried.get() or not isinstance(method, ANSWERS):
        return await make_request(bot, method)
    limiter = None if isinstance(method, AnswerCallbackQuery) else GLOBAL_LIMITER
    try:
        return await call_with_retry(lambda: make_request(bot, method), max_flood_wait=ANSWER_FLOOD_WAIT, limiter=limiter)
    except FloodWaitTooLong as exc:
        raise cast(TelegramRetryAfter, exc.__cause__) from None  # the handlers expect aiogram's own errors


@dataclass(frozen=True)
class Clip:
    """A short film without sound that plays by itself, or a still picture."""

    file: InputFile | str
    cover: InputFile | None = None
    moving: bool = True


async def send_clip(bot: Bot, chat_id: int, clip: Clip, **more: Any) -> Message:
    if clip.moving:
        return await bot.send_animation(chat_id, clip.file, thumbnail=clip.cover, request_timeout=UPLOAD_TIMEOUT, **more)
    return await bot.send_photo(chat_id, clip.file, request_timeout=UPLOAD_TIMEOUT, **more)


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

    async def send_clip(self, clip: Clip) -> Message:
        return await call_with_retry(lambda: send_clip(self.bot, self.chat_id, clip, **self._bc()), max_flood_wait=self.max_flood_wait)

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

    async def send_venue(self, latitude: float, longitude: float, title: str, address: str) -> Message:
        """A place on the map with its name and address."""
        return await call_with_retry(
            lambda: self.bot.send_venue(
                chat_id=self.chat_id, latitude=latitude, longitude=longitude, title=title, address=address, **self._bc()
            ),
            max_flood_wait=self.max_flood_wait,
        )

    async def delete(self, message_ids: Sequence[int]) -> bool:
        """False = Telegram did not delete them. Never raises: whatever comes after the deletion must still happen."""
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
        except SEND_ERRORS as exc:
            logger.info("delete failed in chat %s: %s", self.chat_id, exc)
            return False


async def send_file(bot: Bot, telegram_id: int, path: Path, filename: str, caption: str) -> Message:
    """Upload a file from the disk. Errors are the caller's business: the user is waiting for this file."""
    return await call_with_retry(
        lambda: bot.send_document(telegram_id, FSInputFile(path, filename=filename), caption=caption, request_timeout=UPLOAD_TIMEOUT)
    )


async def download_file(bot: Bot, file_id: str, destination: Path | None = None, *, max_size: int) -> BinaryIO | None:
    """Save a file from Telegram (or return it if no destination is given), starting over when the transfer breaks.

    Problems with Telegram end as one of SEND_ERRORS, a file over `max_size` as TelegramEntityTooLarge.
    """

    async def attempt() -> BinaryIO | None:
        file = await bot.get_file(file_id)
        if not file.file_path or (file.file_size or 0) > max_size:
            raise TelegramEntityTooLarge(GetFile(file_id=file_id), "file is too big")
        try:
            return await bot.download_file(file.file_path, destination=destination, timeout=DOWNLOAD_TIMEOUT)
        except (aiohttp.ClientError, TimeoutError) as exc:
            # Its own text may hold the address of the file, and the token is a part of that address.
            raise TelegramNetworkError(GetFile(file_id=file_id), f"download interrupted: {type(exc).__name__}") from None

    return await call_with_retry(attempt)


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
    except SEND_ERRORS as exc:
        logger.warning("notify_user(%s) failed: %s", telegram_id, exc)
    return None
