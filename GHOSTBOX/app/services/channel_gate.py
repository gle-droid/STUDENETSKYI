"""Required channel: users must be subscribed to the bot's channel to use GHOSTBOX.

Telegram only shows a channel's members to its admins, so the bot has to be an admin of the
channel (no extra rights needed). Until it is, the check cannot run and lets everyone through,
with one warning in the log, instead of locking every user out.

Every message in a connected chat asks this gate, so answers are remembered: Telegram is not
asked again and again about the same person.
"""

from __future__ import annotations

import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter

from app.config import Settings
from app.utils.locks import KeyedLock
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

MEMBER_STATUSES = {"creator", "administrator", "member"}
YES_SECONDS = 600.0  # a confirmed subscription is not re-checked for this long
NO_SECONDS = 30.0
PAUSE_SECONDS = 60.0  # the check itself fails: do not try it with every message


class ChannelGate:
    def __init__(self, bot: Bot, config: Settings) -> None:
        self.bot = bot
        self.channel = config.required_channel
        self.admins = set(config.admin_ids)
        self._answers: RecentDict[int, tuple[bool, float]] = RecentDict(100_000)  # telegram id -> (subscribed, valid until)
        self._asking = KeyedLock()
        self._paused_until = 0.0
        self._warned = False

    @property
    def enabled(self) -> bool:
        return bool(self.channel)

    @property
    def url(self) -> str:
        return f"https://t.me/{self.channel.lstrip('@')}"

    async def _is_member(self, telegram_id: int) -> bool:
        member = await self.bot.get_chat_member(self.channel, telegram_id)
        return member.status in MEMBER_STATUSES or (member.status == "restricted" and bool(getattr(member, "is_member", False)))

    async def allows(self, telegram_id: int, *, ask_again: bool = False) -> bool:
        """`ask_again`: do not trust a "no" from a moment ago, the person may have subscribed since."""
        if not self.channel or telegram_id in self.admins:
            return True
        async with self._asking.of(telegram_id):  # messages of one person that came together ask Telegram once
            subscribed, valid_until = self._answers.get(telegram_id, (False, 0.0))
            if valid_until > time.monotonic() and (subscribed or not ask_again):
                return subscribed
            if self._paused_until > time.monotonic():
                return True
            try:
                subscribed = await self._is_member(telegram_id)
            except TelegramAPIError as exc:
                self._failed(telegram_id, exc)
                return True
            self._answers[telegram_id] = (subscribed, time.monotonic() + (YES_SECONDS if subscribed else NO_SECONDS))
            return subscribed

    def _failed(self, telegram_id: int, exc: TelegramAPIError) -> None:
        text = str(exc).lower()
        if isinstance(exc, TelegramBadRequest) and ("user" in text or "participant" in text):
            self._answers[telegram_id] = (True, time.monotonic() + PAUSE_SECONDS)  # only this person cannot be checked
            return
        pause = exc.retry_after if isinstance(exc, TelegramRetryAfter) else 0
        self._paused_until = time.monotonic() + max(PAUSE_SECONDS, pause)
        if not self._warned:
            self._warned = True
            logger.warning("cannot check subscriptions to %s (make the bot an admin of the channel): %s", self.channel, exc)
