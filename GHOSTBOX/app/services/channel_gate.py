"""Required channel: users must be subscribed to the bot's channel to use GHOSTBOX.

Telegram only shows a channel's members to its admins, so the bot has to be an admin of the
channel (no extra rights needed). Until it is, the check cannot run and lets everyone through,
with one warning in the log, instead of locking every user out.
"""

from __future__ import annotations

import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from app.config import Settings

logger = logging.getLogger(__name__)

MEMBER_STATUSES = {"creator", "administrator", "member"}
CACHE_SECONDS = 600.0  # a confirmed subscription is not re-checked for this long


class ChannelGate:
    def __init__(self, bot: Bot, config: Settings) -> None:
        self.bot = bot
        self.channel = config.required_channel
        self.admins = set(config.admin_ids)
        self._confirmed: dict[int, float] = {}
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

    async def allows(self, telegram_id: int) -> bool:
        if not self.channel or telegram_id in self.admins:
            return True
        now = time.monotonic()
        if self._confirmed.get(telegram_id, 0.0) > now:
            return True
        try:
            ok = await self._is_member(telegram_id)
        except TelegramAPIError as exc:
            if not self._warned:
                self._warned = True
                logger.warning("cannot check subscriptions to %s (make the bot an admin of the channel): %s", self.channel, exc)
            return True
        if ok:
            self._confirmed[telegram_id] = now + CACHE_SECONDS
            if len(self._confirmed) > 100_000:
                self._confirmed.clear()
        return ok
