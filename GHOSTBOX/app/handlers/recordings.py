"""`.say` and `.mic` are on: something else comes instead of what the owner has just recorded, in a chat or with the bot."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable

from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message

from app.container import Services
from app.database.models import User
from app.i18n import t
from app.integrations.telegram import SEND_ERRORS, ChatSender, FloodWaitTooLong, notify_user
from app.services.chat_modes import MIC, SAY
from app.services.clips import MAX_SECONDS, ClipError, is_own
from app.services.mic_service import BY_NAME, EFFECTS
from app.services.say_service import Order

logger = logging.getLogger(__name__)
_tasks: set[asyncio.Task[None]] = set()


async def _maker(services: Services, user: User, message: Message) -> tuple[str, Callable[[ChatSender], Awaitable[Message]]] | None:
    """The feature that is on for this recording and how it sends what takes the place."""
    recorded = message.voice or message.video_note
    if recorded is None or recorded.duration > MAX_SECONDS or not is_own(message, user.telegram_id):
        return None
    if message.voice:
        enabled, config = await services.modes.active(user.id, message.chat.id, SAY)
        if enabled:
            order = Order.saved(config)
            return SAY, lambda sender: services.say.say(user.id, sender, message, order, wait=True)
    enabled, config = await services.modes.active(user.id, message.chat.id, MIC)
    if not enabled:
        return None
    effect = BY_NAME.get(str(config.get("name")), EFFECTS[0])
    return MIC, lambda sender: services.mic.change(user.id, sender, message, effect, wait=True)


async def remake(
    services: Services,
    user: User,
    message: Message,
    sender: ChatSender,
    lang: str,
    *,
    done: Callable[[Message], Awaitable[None]] | None = None,
    failed: Callable[[], Awaitable[None]] | None = None,
) -> bool:
    """True = it is being made in the background. Then `done` gets what was sent, or `failed` is called and the owner is told why."""
    making = await _maker(services, user, message)
    if making is None:
        return False
    feature, make = making

    async def work() -> None:
        try:
            with contextlib.suppress(*SEND_ERRORS):  # only a hint that something is coming
                await sender.send_action("record_video_note" if message.video_note else "record_voice")
            sent = await make(sender)
        except (ClipError, TelegramAPIError, FloodWaitTooLong) as exc:
            logger.warning(".%s: the message stays: %s", feature, exc)
            if failed is not None:
                await failed()
            reason = exc.reason if isinstance(exc, ClipError) else "failed"
            await notify_user(sender.bot, user.telegram_id, t(lang, f"{feature}.{reason}"))
            return
        logger.info(".%s: sent instead of a %s", feature, message.content_type)
        if done is not None:
            await done(sent)

    task = asyncio.create_task(work())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return True
