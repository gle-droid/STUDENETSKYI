"""Growth: referral links (both people get Pro days) and Pro gifts (paid links for a friend)."""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from dataclasses import dataclass
from urllib.parse import quote

from aiogram import Bot
from sqlalchemy import select, update

from app.config import Settings
from app.database.database import Database
from app.database.models import GiftCode, User, utcnow
from app.database.repositories import SettingsRepo
from app.i18n import count, t
from app.integrations.telegram import notify_user
from app.services.audit import AuditLog
from app.services.pro_service import ProService
from app.services.settings_service import SettingsService
from app.utils.formatting import h

logger = logging.getLogger(__name__)

REF_PREFIX = "ref_"
GIFT_PREFIX = "gift_"
MAX_ID = 2**31 - 1  # what an id column can hold: anybody can type any number into a /start link


def share_url(link: str, text: str) -> str:
    return f"https://t.me/share/url?url={quote(link, safe='')}&text={quote(text, safe='')}"


def new_gift(buyer_id: int, months: int, days: int, stars: int) -> GiftCode:
    return GiftCode(code=secrets.token_urlsafe(9), buyer_id=buyer_id, months=months, days=days, stars=stars)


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
        if referrer_id == user.id or not 0 < referrer_id <= MAX_ID:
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
        days = self.config.ref_bonus_days
        await self.pro.add_days(user_id, days, {"ref.rewarded": True})

        referrer = await self._user(referrer_id)
        if referrer is None:
            return days
        async with self._lock:
            ref_prefs = await self.settings.prefs(referrer_id)
            invited_now = int(ref_prefs.get("ref.count") or 0) + 1
            until = None  # invited enough people already: counted, but without days
            if invited_now <= self.config.ref_max_rewards:
                earned = {"ref.count": invited_now, "ref.days": int(ref_prefs.get("ref.days") or 0) + days}
                until = await self.pro.add_days(referrer_id, days, earned)
            else:
                await self.settings.set(referrer_id, "ref.count", invited_now)
        lang = self.settings.resolve_language(ref_prefs, referrer.language_code)
        invited = await self._user(user_id)
        name = h((invited.first_name or invited.username or "?") if invited else "?")
        if until is not None:
            text = t(lang, "ref.rewarded", name=name, days=count(lang, "day", days), until=_date(until))
        else:
            text = t(lang, "ref.joined_no_bonus", name=name, max=self.config.ref_max_rewards)
        await notify_user(self.bot, referrer.telegram_id, text)
        await self.audit.log(referrer_id, "ref.rewarded", invited=user_id, count=invited_now)
        return days

    # ------------------------------------------------------------------ gifts
    async def create_gift(self, buyer_id: int, months: int, days: int, stars: int, tx: str) -> str:
        gift = new_gift(buyer_id, months, days, stars)
        code = gift.code
        async with self.db.session() as s:
            s.add(gift)
            await self.audit.log_in(s, buyer_id, "gift.created", months=months, stars=stars, tx=tx)
        return code

    async def unopened_gifts(self, buyer_id: int, limit: int = 5) -> list[tuple[str, int]]:
        """(link, months) of the paid gifts nobody has received yet, the newest first."""
        query = select(GiftCode.code, GiftCode.months).where(GiftCode.buyer_id == buyer_id, GiftCode.redeemed_at.is_(None))
        async with self.db.session() as s:
            rows = (await s.execute(query.order_by(GiftCode.id.desc()).limit(limit))).all()
        return [(self.link(GIFT_PREFIX + code), months) for code, months in rows]

    async def redeem(self, user: User, code: str) -> GiftResult:
        async with self.pro.lock:
            left = max(await self.pro.until(user.id), int(time.time()))
            async with self.db.session() as s:  # the code and the days in one piece: a gift is never used up for nothing
                gift = (await s.execute(select(GiftCode).where(GiftCode.code == code))).scalar_one_or_none()
                if gift is None:
                    return GiftResult("not_found")
                if gift.buyer_id == user.id:
                    return GiftResult("own")
                # By the date: `redeemed_by` becomes empty again when that person deletes their data.
                claimed = await s.execute(
                    update(GiftCode)
                    .where(GiftCode.id == gift.id, GiftCode.redeemed_at.is_(None))
                    .values(redeemed_by=user.id, redeemed_at=utcnow())
                )
                if claimed.rowcount != 1:
                    return GiftResult("used")
                buyer_id, days, months = gift.buyer_id, gift.days, gift.months
                until = left + days * 86400
                await SettingsRepo(s).set(user.id, "pro.until", until)
            self.settings.forget(user.id)
        await self.audit.log(user.id, "gift.redeemed", months=months)
        buyer = await self._user(buyer_id) if buyer_id else None
        if buyer is not None:
            prefs = await self.settings.prefs(buyer.id)
            lang = self.settings.resolve_language(prefs, buyer.language_code)
            name = h(user.first_name or user.username or "?")
            await notify_user(self.bot, buyer.telegram_id, t(lang, "gift.buyer_notice", name=name, period=count(lang, "month", months)))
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
            return t(lang, "gift.redeemed", days=count(lang, "day", result.days), until=_date(result.until))
        return t(lang, f"gift.{result.status}")

    async def _user(self, user_id: int) -> User | None:
        async with self.db.session() as s:
            return await s.get(User, user_id)


def _date(ts: int) -> str:
    from datetime import UTC, datetime

    return datetime.fromtimestamp(ts, UTC).strftime("%d.%m.%Y")
