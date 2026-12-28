"""GHOSTBOX Pro: a Telegram Stars subscription (and a one-time free trial).

The expiry is a unix timestamp in the user's settings (`pro.until`), so it survives restarts
and needs no migration. Telegram renews Stars subscriptions itself; each renewal arrives as a
new successful payment and moves the expiry forward.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError, TelegramServerError
from aiogram.methods import SendMessage
from sqlalchemy import select

from app.config import Settings
from app.database.models import User, UserSetting
from app.i18n import t
from app.integrations.telegram import FloodWaitTooLong, call_with_retry
from app.keyboards.common import renew_markup
from app.services.channel_gate import ChannelGate
from app.services.settings_service import AlsoSave, Prefs, SettingsService
from app.services.task_manager import TaskManager
from app.services.user_service import UserService
from app.utils.formatting import fmt_datetime

logger = logging.getLogger(__name__)

PAYLOAD = "ghostbox_pro"  # 1 month (kept from the old monthly subscription, so its renewals still count)
REMIND_BEFORE = 86400  # warn a day before Pro ends
REMIND_END_WINDOW = 3 * 86400  # say "it ended" only about recent expiries


@dataclass(frozen=True)
class Plan:
    months: int
    payload: str
    price: int
    days: int
    gift: bool = False  # bought for someone else: the buyer gets a link instead of the days
    double: bool = False  # sold at 1+1: `days` are already twice the time, `months` are the paid ones

    @property
    def total_months(self) -> int:
        return self.months * (2 if self.double else 1)


def promo_on(config: Settings) -> bool:
    """1+1 is on up to the end of its last day; after that the plans go back by themselves."""
    last = config.pro_promo_until
    return last is not None and datetime.now(ZoneInfo(config.default_timezone)).date() <= last


def _single_plans(config: Settings) -> list[Plan]:
    return [
        Plan(1, PAYLOAD, config.pro_price_stars, 30),
        Plan(3, "ghostbox_pro_3m", config.pro_price_3m_stars, 90),
        Plan(6, "ghostbox_pro_6m", config.pro_price_6m_stars, 180),
        Plan(12, "ghostbox_pro_12m", config.pro_price_12m_stars, 365),
    ]


GIFT_PAYLOAD_PREFIX = "gift_"
DOUBLE_PAYLOAD_SUFFIX = "_x2"


def _doubled(plan: Plan) -> Plan:
    return replace(plan, payload=plan.payload + DOUBLE_PAYLOAD_SUFFIX, days=plan.days * 2, double=True)


def plans(config: Settings) -> list[Plan]:
    """What is on sale now. Every plan is one payment that adds its days, no auto-renewal: the bot reminds to renew."""
    single = _single_plans(config)
    return [_doubled(p) for p in single] if promo_on(config) else single


def gift_plans(config: Settings) -> list[Plan]:
    return [replace(p, payload=GIFT_PAYLOAD_PREFIX + p.payload, gift=True) for p in plans(config)]


def plan_for(config: Settings, payload: str) -> Plan | None:
    """What a payment was made for, whether or not the 1+1 promotion is on now: the payload itself tells it."""
    known = [plan for single in _single_plans(config) for plan in (single, _doubled(single))]
    known += [replace(p, payload=GIFT_PAYLOAD_PREFIX + p.payload, gift=True) for p in known]
    return next((p for p in known if p.payload == payload), None)


def on_sale(config: Settings, payload: str) -> Plan | None:
    """The plan if it can be bought now: a button from before the promotion was switched on or off cannot."""
    return next((p for p in plans(config) + gift_plans(config) if p.payload == payload), None)


def discount(config: Settings, plan: Plan) -> int:
    """Percent saved against paying monthly for the same number of months."""
    full = config.pro_price_stars * plan.months
    return max(0, round((full - plan.price) * 100 / full)) if full else 0


class ProService:
    def __init__(self, settings: SettingsService, config: Settings, channel: ChannelGate | None = None) -> None:
        self.settings = settings
        self.config = config
        self.channel = channel
        self.on_trial: Callable[[int], Awaitable[int]] | None = None  # referral reward, set by the container
        self.connected: Callable[[int], Awaitable[bool]] | None = None  # has the user connected the bot? set by the container
        self.lock = asyncio.Lock()  # days are added one change at a time, or one of two payments would be lost
        self.payments = asyncio.Lock()  # "is it recorded?" and "record it" of one payment go together

    async def until(self, user_id: int) -> int:
        return int((await self.settings.prefs(user_id)).get("pro.until") or 0)

    async def is_pro(self, user_id: int) -> bool:
        return await self.until(user_id) > time.time()

    async def has_access(self, user_id: int, telegram_id: int | None = None) -> bool:
        """The bot is paid after the trial: True for admins, during the trial or with Pro.

        A user who has connected the bot and never had the trial gets it here, on first use.
        """
        if telegram_id is not None and telegram_id in self.config.admin_ids:
            return True
        if telegram_id is not None and self.channel is not None and not await self.channel.allows(telegram_id):
            return False  # not subscribed to the required channel
        if await self.is_pro(user_id):
            return True
        return await self.start_trial(user_id)

    async def trial_waits(self, user_id: int) -> bool:
        """The user has not had the trial yet: it begins when they connect the bot."""
        return self.config.pro_trial_days > 0 and not (await self.settings.prefs(user_id)).get("pro.trial_used")

    async def start_trial(self, user_id: int) -> bool:
        """Give the free trial once per user, as soon as the bot is connected. True if it was granted now."""
        if not await self.trial_waits(user_id):
            return False
        if self.connected is not None and not await self.connected(user_id):
            return False  # the days would pass before the bot can be used
        async with self.lock:
            if (await self.settings.prefs(user_id)).get("pro.trial_used"):
                return False  # another update of the same user was faster
            # Added to what is there: a new person may have come by the link of a gift or of a promo code.
            start = max(await self.until(user_id), int(time.time()))
            await self._extend(user_id, start + self.config.pro_trial_days * 86400, {"pro.trial_used": True})
        if self.on_trial is not None:
            try:
                await self.on_trial(user_id)
            except Exception:  # a referral problem must not break the trial
                logger.exception("referral reward failed for user %s", user_id)
        return True

    async def add_days(self, user_id: int, days: int, reason: Mapping[str, Any] | None = None) -> int:
        """Add days to the time left (or from now). `reason`: the settings that tell what they were given for. Returns the new expiry."""
        async with self.lock:
            return await self._extend(user_id, max(await self.until(user_id), int(time.time())) + days * 86400, reason)

    async def paid(self, user_id: int, expires_at: datetime | int | None = None, days: int = 30, record: AlsoSave | None = None) -> int:
        """Record a payment (first one, a renewal or a 3/6/12-month plan). Returns the new expiry.

        `record` writes the payment down together with the days, so it is never counted twice.

        The paid days are added to the time left, so buying a plan while Pro is active never
        loses days. A renewal of an old Stars subscription also respects Telegram's expiry date.
        """
        async with self.lock:
            target = max(await self.until(user_id), int(time.time())) + days * 86400
            if isinstance(expires_at, datetime):
                target = max(target, int(expires_at.replace(tzinfo=expires_at.tzinfo or UTC).timestamp()))
            elif isinstance(expires_at, int) and expires_at > 0:
                target = max(target, expires_at)
            return await self._extend(user_id, target, also=record)

    async def extend_to(self, user_id: int, target: int) -> int:
        async with self.lock:
            return await self._extend(user_id, target)

    async def _extend(self, user_id: int, target: int, reason: Mapping[str, Any] | None = None, also: AlsoSave | None = None) -> int:
        """Saved together with the reason: nobody uses up the trial or a bonus without getting its days."""
        new = max(await self.until(user_id), target)
        await self.settings.set_many(user_id, {**(reason or {}), "pro.until": new}, also)
        return new

    async def stop_unpaid(self, tasks: TaskManager, users: UserService) -> int:
        """A periodic job: what was started before Pro ended (`.spam`, `.print`) does not run on. Returns how many were stopped."""
        stopped = 0
        for user_id in tasks.owners():
            user = await users.get(user_id)
            if user is not None and not await self.has_access(user_id, user.telegram_id):
                stopped += len(await tasks.cancel_where(user_id))
        return stopped

    def _reminder(self, lang: str, prefs: Prefs, stage: str, until: int) -> str:
        """What is lost without Pro, what the bot has caught for this person, and the price."""
        date = fmt_datetime(datetime.fromtimestamp(until, UTC), str(prefs.get("timezone")))
        parts = [t(lang, stage, until=date), t(lang, "pro.reminder_blind" if prefs.antidelete_any else "pro.reminder_lost")]
        if caught := int(prefs.get("antidelete.caught")):
            parts.append(t(lang, "pro.reminder_caught", count=caught))
        price = t(lang, "pro.reminder_price", price=self.config.pro_price_stars)
        last = self.config.pro_promo_until
        if last is not None and promo_on(self.config) and not prefs.get("promo.off"):
            price += " " + t(lang, "pro.reminder_promo", until=last.strftime("%d.%m.%Y"))
        return "\n\n".join([*parts, price])

    async def remind(self, bot: Bot) -> int:
        """Tell users a day before Pro (or the trial) ends, and once when it has ended. Returns messages sent."""
        now = int(time.time())
        sent = 0
        async with self.settings.db.session() as s:
            rows = (
                await s.execute(
                    select(UserSetting.user_id, UserSetting.setting_value, User.telegram_id, User.language_code)
                    .join(User, User.id == UserSetting.user_id)
                    .where(UserSetting.setting_key == "pro.until")
                )
            ).all()
        for user_id, raw_until, telegram_id, language_code in rows:
            try:
                until = int(raw_until or 0)
            except (TypeError, ValueError):
                continue
            if not until or telegram_id in self.config.admin_ids:
                continue
            if now < until <= now + REMIND_BEFORE:
                stage, key = "pro.reminder_soon", "pro.reminded_soon"
            elif now - REMIND_END_WINDOW < until <= now:
                stage, key = "pro.reminder_end", "pro.reminded_end"
            else:
                continue
            prefs = await self.settings.prefs(user_id)
            if int(prefs.get(key) or 0) == until:
                continue  # already told about this expiry
            lang = self.settings.resolve_language(prefs, language_code)
            text = self._reminder(lang, prefs, stage, until)
            message = SendMessage(chat_id=telegram_id, text=text, reply_markup=renew_markup(lang))
            try:
                await call_with_retry(partial(bot, message))
                sent += 1
            except (TelegramNetworkError, TelegramServerError, FloodWaitTooLong) as exc:
                logger.warning("Pro reminders are put off, Telegram is not available: %s", exc)
                break  # the next run goes on from this user
            except TelegramAPIError as exc:  # e.g. the user blocked the bot: there is no point in trying again
                logger.info("cannot send Pro reminder to user %s: %s", user_id, exc)
            await self.settings.set(user_id, key, until)
        return sent
