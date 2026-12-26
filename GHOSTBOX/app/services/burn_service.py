"""`.burn`: messages of the owner that delete themselves for both sides.

Every message has its own timer, so it goes to the second. The planned deletions are also kept with the
settings of the chat: after a restart the timers start again, and what is overdue goes at once.
A message that is already burning goes whatever is switched off later: it was sent on that condition.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy.exc import SQLAlchemyError

from app.i18n import t
from app.integrations.telegram import TEMPORARY_ERRORS, call_with_retry, notify_user
from app.services.chat_modes import BURN, ChatModes, Mode
from app.services.ghost_service import pending_items
from app.utils.formatting import h

logger = logging.getLogger(__name__)

PAUSES = (5, 15, 60, 300, 900, *(3600,) * 24)  # seconds between the attempts while Telegram is not available


@dataclass(frozen=True)
class Burning:
    user_id: int
    chat_id: int
    message_id: int
    until: int
    connection_id: str

    @property
    def item(self) -> list[Any]:
        return [self.message_id, self.until, self.connection_id]


class BurnService:
    def __init__(self, bot: Bot, modes: ChatModes) -> None:
        self.bot = bot
        self.modes = modes
        self._timers: set[asyncio.Task[None]] = set()

    async def plan(
        self, user_id: int, chat_id: int, connection_id: str, message_id: int, seconds: int, *, owner: int, lang: str, title: str
    ) -> None:
        """Delete this message in so many seconds. `owner`, `lang` and `title` are for the notice if that does not work."""
        burning = Burning(user_id, chat_id, message_id, int(time.time()) + seconds, connection_id)
        about = {"owner": owner, "lang": lang, "title": title}
        self._start(burning, seconds, about)  # first of all: whatever happens to the database, the message goes

        def with_message(_: bool, config: dict[str, Any]) -> Mode:
            return True, {**config, **about, "pending": [*pending_items(config), burning.item]}

        await self.modes.change(user_id, chat_id, BURN, with_message)

    async def resume(self) -> int:
        """After a restart: start the timers again. Returns how many messages are still to go."""
        count = 0
        for user_id, chat_id, config in await self.modes.enabled_everywhere(BURN):
            for message_id, until, connection_id in pending_items(config):
                self._start(Burning(user_id, chat_id, message_id, until, connection_id), until - time.time(), config)
                count += 1
        return count

    async def shutdown(self) -> None:
        """The planned deletions stay in the database for the next start."""
        timers = list(self._timers)
        for timer in timers:
            timer.cancel()
        await asyncio.gather(*timers, return_exceptions=True)

    def _start(self, burning: Burning, seconds: float, about: dict[str, Any]) -> None:
        timer = asyncio.create_task(self._burn(burning, seconds, about))
        self._timers.add(timer)
        timer.add_done_callback(self._timers.discard)

    async def _burn(self, burning: Burning, seconds: float, about: dict[str, Any]) -> None:
        await asyncio.sleep(max(seconds, 0))
        if not await self._delete(burning):
            lang, title, owner = str(about.get("lang")), str(about.get("title") or burning.chat_id), about.get("owner")
            if isinstance(owner, int):
                await notify_user(self.bot, owner, t(lang, "burn.failed", chat=h(title)))

        def without_message(_: bool, config: dict[str, Any]) -> Mode | None:
            planned = pending_items(config)
            if burning.item not in planned:
                return None  # the owner has deleted their data meanwhile
            rest = [item for item in planned if item != burning.item]
            return bool(rest), {**config, "pending": rest}

        try:
            await self.modes.change(burning.user_id, burning.chat_id, BURN, without_message)
        except SQLAlchemyError:
            logger.exception("a burnt message is not crossed out")

    async def _delete(self, burning: Burning) -> bool:
        for pause in (*PAUSES, None):
            try:
                await call_with_retry(lambda: self.bot.delete_business_messages(burning.connection_id, [burning.message_id]))
                return True
            except TEMPORARY_ERRORS as exc:
                logger.info("burning postponed in chat %s: %s", burning.chat_id, exc)
                if pause is not None:
                    await asyncio.sleep(pause)
            except TelegramAPIError as exc:
                logger.warning("a message does not burn in chat %s: %s", burning.chat_id, exc)
                break
        return False
