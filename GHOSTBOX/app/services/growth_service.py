"""Growth: referral links (both people get Pro days) and Pro gifts (paid links for a friend)."""

from __future__ import annotations

import asyncio
import logging
import secrets
from dataclasses import dataclass
from urllib.parse import quote

from aiogram import Bot
from sqlalchemy import select, update

from app.config import Settings
from app.database.database import Database
from app.database.models import GiftCode, User, utcnow
from app.i18n import t
from app.integrations.telegram import notify_user
from app.services.audit import AuditLog
from app.services.pro_service import ProService
from app.services.settings_service import SettingsService
from app.utils.formatting import h

logger = logging.getLogger(__name__)

REF_PREFIX = "ref_"
GIFT_PREFIX = "gift_"


def share_url(link: str, text: str) -> str:
    return f"https://t.me/share/url?url={quote(link, safe='')}&text={quote(text, safe='')}"


@dataclass(frozen=True)
class GiftResult:
    status: str  # ok / not_found / used / own
    days: int = 0
    until: int = 0


class GrowthService:
    def __init__(self, db: Database, bot: Bot, settings: SettingsService, pro: ProService, config: Settings, audit: AuditLog) -> None:
        self.db = db
        self.bot = bot
        self.settings = settings
        self.pro = pro
        self.config = config
        self.audit = audit
        self.bot_username = ""
        self._lock = asyncio.Lock()  # two invited people at once: count both

    def link(self, payload: str) -> str:
        return f"https://t.me/{self.bot_username}?start={payload}"

    # ------------------------------------------------------------------ referrals
    def ref_link(self, user_id: int) -> str:
        return self.link(f"{REF_PREFIX}{user_id}")

    async def remember_referrer(self, user: User, payload: str | None, created: bool) -> None:
        """A brand-new user came by someone's link: remember who invited them (rewarded on activation)."""
        if not created or not payload or not payload.startswith(REF_PREFIX):
            return
        try:
            referrer_id = int(payload.removeprefix(REF_PREFIX))
        except ValueError:
            return
        if referrer_id == user.id:
            return
        async with self.db.session() as s:
            exists = await s.get(User, referrer_id)
        if exists is None:
            return
        await self.settings.set(user.id, "ref.by", referrer_id)

    async def on_trial(self, user_id: int) -> int:
        """The invited user got the trial (so they are subscribed and real): reward both. Returns bonus days."""
        prefs = await self.settings.prefs(user_id)
        referrer_id = int(prefs.get("ref.by") or 0)
        if not referrer_id or prefs.get("ref.rewarded"):
            return 0
        await self.settings.set(user_id, "ref.rewarded", True)
        days = self.config.ref_bonus_days
        await self.pro.add_days(user_id, days)

        referrer = await self._user(referrer_id)
        if referrer is None:
            return days
        async with self._lock:
            ref_prefs = await self.settings.prefs(referrer_id)
            count = int(ref_prefs.get("ref.count") or 0) + 1
            await self.settings.set(referrer_id, "ref.count", count)
            if count <= self.config.ref_max_rewards:
                await self.settings.set(referrer_id, "ref.days", int(ref_prefs.get("ref.days") or 0) + days)
        lang = self.settings.resolve_language(ref_prefs, referrer.language_code)
        invited = await self._user(user_id)
        name = h((invited.first_name or invited.username or "?") if invited else "?")
        if count <= self.config.ref_max_rewards:
            until = await self.pro.add_days(referrer_id, days)
            text = t(lang, "ref.rewarded", name=name, days=days, until=_date(until))
        else:
            text = t(lang, "ref.joined_no_bonus", name=name, max=self.config.ref_max_rewards)
        await notify_user(self.bot, referrer.telegram_id, text)
        await self.audit.log(referrer_id, "ref.rewarded", invited=user_id, count=count)
        return days

    # ------------------------------------------------------------------ gifts
    async def create_gift(self, buyer_id: int, months: int, days: int, stars: int, tx: str) -> str:
        code = secrets.token_urlsafe(9)
        async with self.db.session() as s:
            s.add(GiftCode(code=code, buyer_id=buyer_id, months=months, days=days, stars=stars))
        await self.audit.log(buyer_id, "gift.created", months=months, stars=stars, tx=tx)
        return code

    async def redeem(self, user: User, code: str) -> GiftResult:
        async with self.db.session() as s:
            gift = (await s.execute(select(GiftCode).where(GiftCode.code == code))).scalar_one_or_none()
            if gift is None:
                return GiftResult("not_found")
            if gift.buyer_id == user.id:
                return GiftResult("own")
            claimed = await s.execute(
                update(GiftCode)
                .where(GiftCode.id == gift.id, GiftCode.redeemed_by.is_(None))
                .values(redeemed_by=user.id, redeemed_at=utcnow())
            )
            if claimed.rowcount != 1:
                return GiftResult("used")
            buyer_id, days, months = gift.buyer_id, gift.days, gift.months
        until = await self.pro.add_days(user.id, days)
        await self.audit.log(user.id, "gift.redeemed", months=months)
        buyer = await self._user(buyer_id) if buyer_id else None
        if buyer is not None:
            prefs = await self.settings.prefs(buyer.id)
            lang = self.settings.resolve_language(prefs, buyer.language_code)
            name = h(user.first_name or user.username or "?")
            await notify_user(self.bot, buyer.telegram_id, t(lang, "gift.buyer_notice", name=name, months=months))
        return GiftResult("ok", days, until)

    async def handle_start(self, user: User, payload: str | None, created: bool) -> str | None:
        """Process a /start payload. Returns a message for the user, if any."""
        if not payload:
            return None
        await self.remember_referrer(user, payload, created)
        if not payload.startswith(GIFT_PREFIX):
            return None
        prefs = await self.settings.prefs(user.id)
        lang = self.settings.resolve_language(prefs, user.language_code)
        result = await self.redeem(user, payload.removeprefix(GIFT_PREFIX))
        if result.status == "ok":
            return t(lang, "gift.redeemed", days=result.days, until=_date(result.until))
        return t(lang, f"gift.{result.status}")

    async def _user(self, user_id: int) -> User | None:
        async with self.db.session() as s:
            return await s.get(User, user_id)


def _date(ts: int) -> str:
    from datetime import UTC, datetime

    return datetime.fromtimestamp(ts, UTC).strftime("%d.%m.%Y")
