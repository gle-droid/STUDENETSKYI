"""The warning of `.warn` in the chat shows by itself how many messages are left."""

from __future__ import annotations

import logging

from app.i18n import count, t
from app.integrations.telegram import SEND_ERRORS, ChatSender
from app.services.chat_modes import WARN, ChatModes
from app.utils.locks import KeyedLock

logger = logging.getLogger(__name__)

FLOOD_WAIT = 5  # seconds: a number that is late is of no use, the next message brings a newer one


def warning(lang: str, left: int) -> str:
    return t(lang, "warn.to_partner", left=count(lang, "message", left))


class WarnCounter:
    def __init__(self, modes: ChatModes) -> None:
        self.modes = modes
        self._locks = KeyedLock()
        self.counting = KeyedLock()  # by user and chat: between the last message and the mute no other one is looked at

    async def update(self, user_id: int, sender: ChatSender, lang: str, message_id: int | None) -> None:
        """The edits go one after another, and each writes the newest number: a slow one cannot bring an old number back."""
        async with self._locks.of((user_id, sender.chat_id)):
            on, config = await self.modes.get(user_id, sender.chat_id, WARN)
            if on and message_id is not None and config.get("message") == message_id:
                await self._write(sender, message_id, warning(lang, int(config.get("count", 1))))

    async def end(self, user_id: int, sender: ChatSender, lang: str, message_id: int | None, *, muted: bool) -> None:
        """The last thing the warning says: the messages are over, or it is taken back."""
        async with self._locks.of((user_id, sender.chat_id)):
            if message_id is not None:
                await self._write(sender, message_id, t(lang, "warn.over" if muted else "warn.taken_back"))

    async def _write(self, sender: ChatSender, message_id: int, text: str) -> None:
        try:
            await sender.edit_text(message_id, text)
        except SEND_ERRORS as exc:
            logger.info(".warn: the number in the chat stays as it is: %s", exc)
