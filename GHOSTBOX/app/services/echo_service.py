"""`.echo`: repeat the chat partner's incoming messages (text and media) in the same chat.

Loop safety: only messages from the other party are echoed — never the owner's own
messages and never messages sent by a bot on the owner's behalf (`sender_business_bot`),
so the bot cannot trigger itself. Echo copies are remembered so edits can be mirrored.
"""

from __future__ import annotations

import logging
import time
from collections import OrderedDict, deque

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import Message

from app.integrations.telegram import ChatSender, FloodWaitTooLong
from app.services.chat_modes import ECHO, ChatModes
from app.utils.media import extract_media

logger = logging.getLogger(__name__)

MAX_PER_MINUTE = 20
ECHOABLE_MEDIA = {"photo", "video", "animation", "document", "audio", "voice", "video_note", "sticker"}


class EchoService:
    def __init__(self, modes: ChatModes) -> None:
        self.modes = modes
        self._copies: OrderedDict[tuple[str, int, int], tuple[int, str]] = OrderedDict()
        self._rate: dict[tuple[int, int], deque[float]] = {}

    async def enable(self, user_id: int, chat_id: int) -> None:
        await self.modes.set(user_id, chat_id, ECHO, True)

    async def disable(self, user_id: int, chat_id: int) -> bool:
        was = await self.modes.is_enabled(user_id, chat_id, ECHO)
        if was:
            await self.modes.set(user_id, chat_id, ECHO, False)
        return was

    async def is_enabled(self, user_id: int, chat_id: int) -> bool:
        return await self.modes.is_enabled(user_id, chat_id, ECHO)

    def _allow(self, user_id: int, chat_id: int) -> bool:
        now = time.monotonic()
        window = self._rate.setdefault((user_id, chat_id), deque())
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= MAX_PER_MINUTE:
            return False
        window.append(now)
        return True

    def _remember(self, scope: str, chat_id: int, source_id: int, copy_id: int, kind: str) -> None:
        self._copies[(scope, chat_id, source_id)] = (copy_id, kind)
        while len(self._copies) > 20_000:
            self._copies.popitem(last=False)

    async def handle_incoming(self, user_id: int, sender: ChatSender, message: Message) -> bool:
        """Echo one incoming message. Returns True if something was sent."""
        if not self._allow(user_id, message.chat.id):
            logger.info("echo rate limit hit for user=%s chat=%s", user_id, message.chat.id)
            return False
        scope = sender.business_connection_id or "bot"
        try:
            if message.text:
                copy = await sender.send_text(message.text, entities=message.entities)
                self._remember(scope, message.chat.id, message.message_id, copy.message_id, "text")
                return True
            media = extract_media(message)
            if media is not None and media.media_type in ECHOABLE_MEDIA:
                copy = await sender.send_media(
                    media.media_type, media.file_id, caption=message.caption, caption_entities=message.caption_entities
                )
                self._remember(scope, message.chat.id, message.message_id, copy.message_id, "caption")
                return True
        except (FloodWaitTooLong, TelegramForbiddenError, TelegramBadRequest) as exc:
            logger.info("echo failed in chat %s: %s", message.chat.id, exc)
        return False

    async def handle_edit(self, sender: ChatSender, message: Message) -> bool:
        scope = sender.business_connection_id or "bot"
        entry = self._copies.get((scope, message.chat.id, message.message_id))
        if entry is None:
            return False
        copy_id, kind = entry
        try:
            if kind == "text" and message.text:
                await sender.edit_text(copy_id, message.text, entities=message.entities)
                return True
            if kind == "caption":
                await sender.edit_caption(copy_id, message.caption, entities=message.caption_entities)
                return True
        except (FloodWaitTooLong, TelegramForbiddenError, TelegramBadRequest) as exc:
            logger.info("echo edit failed in chat %s: %s", message.chat.id, exc)
        return False
