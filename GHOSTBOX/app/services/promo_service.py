"""Tells the people of the bot about the 1+1 promotion: once each, by day, and never again after "no more promotions"."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from functools import partial
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError, TelegramServerError
from sqlalchemy import select

from app.config import Settings
from app.database.models import User
from app.i18n import t
from app.integrations.telegram import FloodWaitTooLong, call_with_retry
from app.keyboards.common import promo_markup
from app.services.pro_service import promo_on
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

DAYTIME = range(10, 21)  # hours, in the time zone of the bot
SETTLED = timedelta(days=1)  # someone who has just come sees the promotion in the Pro section anyway


class PromoNews:
    def __init__(self, settings: SettingsService, config: Settings) -> None:
        self.settings = settings
        self.config = config

    async def tell(self, bot: Bot) -> int:
        """Send the news to everybody who has not had it. Returns messages sent."""
        last = self.config.pro_promo_until
        if last is None or not promo_on(self.config) or datetime.now(ZoneInfo(self.config.default_timezone)).hour not in DAYTIME:
            return 0
        promo = last.isoformat()
        async with self.settings.db.session() as s:
            query = select(User.id, User.telegram_id, User.language_code)
            query = query.where(User.is_blocked.is_(False), User.created_at < datetime.now(UTC) - SETTLED).order_by(User.id)
            people = (await s.execute(query)).all()
        sent = 0
        for user_id, telegram_id, language_code in people:
            prefs = await self.settings.prefs(user_id)
            if prefs.get("promo.off") or prefs.get("promo.told") == promo:
                continue
            lang = self.settings.resolve_language(prefs, language_code)
            text = t(lang, "promo.news", until=last.strftime("%d.%m.%Y"), price=self.config.pro_price_stars)
            try:
                await call_with_retry(partial(bot.send_message, telegram_id, text, reply_markup=promo_markup(lang)))
                sent += 1
            except (TelegramNetworkError, TelegramServerError, FloodWaitTooLong) as exc:
                logger.warning("the news about the promotion is put off, Telegram is not available: %s", exc)
                break  # the next run goes on from this person
            except TelegramAPIError as exc:  # e.g. the person blocked the bot: there is no point in trying again
                logger.info("cannot tell user %s about the promotion: %s", user_id, exc)
            await self.settings.set(user_id, "promo.told", promo)
        if sent:
            logger.info("people told about the promotion: %s", sent)
        return sent
