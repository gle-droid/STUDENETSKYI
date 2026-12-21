"""GHOSTBOX Pro: a Telegram Stars subscription (and a one-time free trial).

The expiry is a unix timestamp in the user's settings (`pro.until`), so it survives restarts
and needs no migration. Telegram renews Stars subscriptions itself; each renewal arrives as a
new successful payment and moves the expiry forward.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime

from app.config import Settings
from app.services.channel_gate import ChannelGate
from app.services.settings_service import SettingsService

SUBSCRIPTION_PERIOD = 30 * 86400  # the only period Telegram Stars subscriptions support
PAYLOAD = "ghostbox_pro"  # the monthly subscription (Telegram renews it)


@dataclass(frozen=True)
class Plan:
    months: int
    payload: str
    price: int
    days: int
    recurring: bool  # only the monthly plan: Telegram Stars subscriptions are always 30 days


def plans(config: Settings) -> list[Plan]:
    """1 month is a Stars subscription; 3, 6 and 12 months are one payment that adds the days."""
    return [
        Plan(1, PAYLOAD, config.pro_price_stars, 30, True),
        Plan(3, "ghostbox_pro_3m", config.pro_price_3m_stars, 90, False),
        Plan(6, "ghostbox_pro_6m", config.pro_price_6m_stars, 180, False),
        Plan(12, "ghostbox_pro_12m", config.pro_price_12m_stars, 365, False),
    ]


def plan_for(config: Settings, payload: str) -> Plan | None:
    return next((p for p in plans(config) if p.payload == payload), None)


def discount(config: Settings, plan: Plan) -> int:
    """Percent saved against paying monthly for the same number of months."""
    full = config.pro_price_stars * plan.months
    return max(0, round((full - plan.price) * 100 / full)) if full else 0


class ProService:
    def __init__(self, settings: SettingsService, config: Settings, channel: ChannelGate | None = None) -> None:
        self.settings = settings
        self.config = config
        self.channel = channel

    async def until(self, user_id: int) -> int:
        return int((await self.settings.prefs(user_id)).get("pro.until") or 0)

    async def is_pro(self, user_id: int) -> bool:
        return await self.until(user_id) > time.time()

    async def has_access(self, user_id: int, telegram_id: int | None = None) -> bool:
        """The bot is paid after the trial: True for admins, during the trial or with Pro.

        A user who has never had the trial gets it here, on first use.
        """
        if telegram_id is not None and telegram_id in self.config.admin_ids:
            return True
        if telegram_id is not None and self.channel is not None and not await self.channel.allows(telegram_id):
            return False  # not subscribed to the required channel
        if await self.is_pro(user_id):
            return True
        return await self.start_trial(user_id)

    async def start_trial(self, user_id: int) -> bool:
        """Give the free trial once per user. True if it was granted now."""
        if not self.config.pro_trial_days:
            return False
        prefs = await self.settings.prefs(user_id)
        if prefs.get("pro.trial_used"):
            return False
        await self.settings.set(user_id, "pro.trial_used", True)
        await self._extend_to(user_id, int(time.time()) + self.config.pro_trial_days * 86400)
        return True

    async def paid(self, user_id: int, expires_at: datetime | int | None = None, days: int = 30) -> int:
        """Record a payment (first one, a renewal or a 3/6/12-month plan). Returns the new expiry.

        The paid days are added to the time left, so buying a plan while Pro is active never
        loses days. For a subscription Telegram's own expiry date is respected too.
        """
        target = max(await self.until(user_id), int(time.time())) + days * 86400
        if isinstance(expires_at, datetime):
            target = max(target, int(expires_at.replace(tzinfo=expires_at.tzinfo or UTC).timestamp()))
        elif isinstance(expires_at, int) and expires_at > 0:
            target = max(target, expires_at)
        return await self._extend_to(user_id, target)

    async def _extend_to(self, user_id: int, target: int) -> int:
        current = await self.until(user_id)
        new = max(current, target)
        await self.settings.set(user_id, "pro.until", new)
        return new
