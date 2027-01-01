"""Tells the people of the bot about the 1+1 promotion: once, by day, and once more before its last day.

On January 1, 2027 those who have never connected the bot hear once how to do it.

Never again after "no more promotions".
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from functools import partial
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError, TelegramServerError
from aiogram.types import InlineKeyboardMarkup
from sqlalchemy import exists, select

from app.config import Settings
from app.database.models import BusinessConnection, User
from app.i18n import count, t
from app.integrations.telegram import FloodWaitTooLong, call_with_retry
from app.keyboards.common import invite_markup, promo_markup
from app.services.pro_service import promo_on
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

DAYTIME = range(10, 21)  # hours, in the time zone of the bot
LAST_CALL = range(18, 21)  # the same, for the last call
LAST_CALL_OF = date(2027, 1, 1)  # its text is about the promotion that ends on this day and about no other
INVITE_ON = date(2027, 1, 1)
INVITE = range(15, 18)  # hours, as above
SETTLED = timedelta(days=1)  # someone who has just come sees the promotion in the Pro section anyway


class PromoNews:
    def __init__(self, settings: SettingsService, config: Settings) -> None:
        self.settings = settings
        self.config = config

    def _now(self) -> datetime:
        return datetime.now(ZoneInfo(self.config.default_timezone))

    async def tell(self, bot: Bot) -> int:
        """Send the news to everybody who has not had it. Returns messages sent."""
        last, now = self.config.pro_promo_until, self._now()
        if (
            last is None
            or not promo_on(self.config)
            or now.hour not in DAYTIME
            or (last == LAST_CALL_OF and now.date() == last - timedelta(days=1))
        ):
            return 0  # on the day of the last call nothing else comes
        until = last.strftime("%d.%m.%Y")
        sent = await self._send(
            bot,
            datetime.now(UTC) - SETTLED,
            ("promo.told",),
            last.isoformat(),
            lambda lang: t(lang, "promo.news", until=until, price=self.config.pro_price_stars),
        )
        if sent:
            logger.info("people told about the promotion: %s", sent)
        return sent

    async def last_call(self, bot: Bot) -> int:
        """In the afternoon before the last day: once to everybody but those who want no news. Returns messages sent."""
        last, now = self.config.pro_promo_until, self._now()
        if last != LAST_CALL_OF or now.date() != last - timedelta(days=1) or now.hour not in LAST_CALL:
            return 0
        config = self.config
        prices = {
            "m1": config.pro_price_stars,
            "m3": config.pro_price_3m_stars,
            "m6": config.pro_price_6m_stars,
            "m12": config.pro_price_12m_stars,
        }
        before = now.replace(hour=LAST_CALL.start, minute=0, second=0, microsecond=0)  # who comes later sees it in the Pro section
        done = ("promo.last_call", "promo.told")
        sent = await self._send(bot, before, done, last.isoformat(), lambda lang: t(lang, "promo.last_call", **prices))
        if sent:
            logger.info("last call about the promotion: %s", sent)
        return sent

    async def invite(self, bot: Bot) -> int:
        """Once to everybody who started the bot but has never connected it, while the free days still wait for them."""
        now, days = self._now(), self.config.pro_trial_days
        if now.date() != INVITE_ON or now.hour not in INVITE or days <= 0:
            return 0
        name = (await bot.me()).username or ""
        sent = await self._send(
            bot,
            now.replace(hour=INVITE.start, minute=0, second=0, microsecond=0) - SETTLED,
            ("promo.invited",),
            INVITE_ON.isoformat(),
            lambda lang: t(lang, "promo.invite", bot_username=name, days=count(lang, "day", days)),
            invite_markup,
            only_unconnected=True,
        )
        if sent:
            logger.info("invited to connect the bot: %s", sent)
        return sent

    async def _send(
        self,
        bot: Bot,
        came_before: datetime,
        marks: tuple[str, ...],
        promo: str,
        text: Callable[[str], str],
        markup: Callable[[str], InlineKeyboardMarkup] = promo_markup,
        *,
        only_unconnected: bool = False,
    ) -> int:
        """To everybody whose first mark is not `promo` yet; then all the marks are."""
        async with self.settings.db.session() as s:
            query = select(User.id, User.telegram_id, User.language_code)
            query = query.where(User.is_blocked.is_(False), User.created_at < came_before.astimezone(UTC)).order_by(User.id)
            if only_unconnected:
                query = query.where(~exists().where(BusinessConnection.user_id == User.id))
            people = (await s.execute(query)).all()
        sent = 0
        for user_id, telegram_id, language_code in people:
            prefs = await self.settings.prefs(user_id)
            if prefs.get("promo.off") or prefs.get(marks[0]) == promo:
                continue
            if only_unconnected and prefs.get("pro.trial_used"):
                continue  # nothing would be free for them
            lang = self.settings.resolve_language(prefs, language_code)
            try:
                await call_with_retry(partial(bot.send_message, telegram_id, text(lang), reply_markup=markup(lang)))
                sent += 1
            except (TelegramNetworkError, TelegramServerError, FloodWaitTooLong) as exc:
                logger.warning("the news about the promotion is put off, Telegram is not available: %s", exc)
                break  # the next run goes on from this person
            except TelegramAPIError as exc:  # e.g. the person blocked the bot: there is no point in trying again
                logger.info("cannot tell user %s about the promotion: %s", user_id, exc)
            await self.settings.set_many(user_id, dict.fromkeys(marks, promo))
        return sent
