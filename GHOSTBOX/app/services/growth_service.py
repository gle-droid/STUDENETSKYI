"""Growth: referral links (both people get Pro days), Pro gifts (paid links for a friend) and promo codes (free days)."""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import quote

from aiogram import Bot
from sqlalchemy import delete, func, select, update

from app.config import Settings
from app.database.database import Database
from app.database.models import GiftCode, PromoCode, User, utcnow
from app.database.repositories import SettingsRepo
from app.i18n import count, t
from app.integrations.telegram import notify_user
from app.services.audit import AuditLog
from app.services.pro_service import ProService
from app.services.settings_service import MAX_USED_CODES, SettingsService
from app.utils.formatting import h
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

REF_PREFIX = "ref_"
GIFT_PREFIX = "gift_"
CODE_PREFIX = "code_"
CODE_RE = re.compile(r"[\w-]{3,32}")
# The same code typed with the other keyboard: the Cyrillic letters that look like Latin ones, and those that sound like them.
_LOOKS = str.maketrans("АВЕЁКМНОРСТУХІЈЅ", "ABEEKMHOPCTYXIJS")
_SOUNDS = str.maketrans("АБВГДЕЁЗИЙІКЛМНОПРСТУФХ", "ABVGDEEZIIIKLMNOPRSTUFH")
MAX_CODES = 30  # at once: they all fit on one screen
MAX_CODE_DAYS = 365
MAX_CODE_USES = 100_000
WRONG_CODES = 10  # in a row, then nothing is accepted for WRONG_CODES_PAUSE: codes are short and could be guessed
WRONG_CODES_PAUSE = 3600
MAX_ID = 2**31 - 1  # what an id column can hold: anybody can type any number into a /start link


def share_url(link: str, text: str) -> str:
    return f"https://t.me/share/url?url={quote(link, safe='')}&text={quote(text, safe='')}"


def same_code(one: str, other: str) -> bool:
    return one == other or any(one.translate(table) == other.translate(table) for table in (_LOOKS, _SOUNDS))


def typed_code(text: str) -> str:
    """The code itself out of a link, quotes or a sentence that begins with it."""
    words = text.rpartition(f"start={CODE_PREFIX}")[2].upper().split()
    return words[0].strip(".,;:!?\"'`«»“”„()[]*") if words else ""


def new_gift(buyer_id: int, months: int, days: int, stars: int) -> GiftCode:
    return GiftCode(code=secrets.token_urlsafe(9), buyer_id=buyer_id, months=months, days=days, stars=stars)


@dataclass(frozen=True)
class GiftResult:
    status: str  # ok / not_found / used / own
    days: int = 0
    until: int = 0


@dataclass(frozen=True)
class CodeResult:
    status: str  # ok / not_found / already / ended / too_many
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
        # telegram id (it stays after a wipe) -> wrong codes in a row, time of the last one
        self._wrong: RecentDict[int, tuple[int, float]] = RecentDict(10_000)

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

    # ------------------------------------------------------------------ promo codes
    async def create_code(self, code: str, days: int, max_uses: int) -> PromoCode | None:
        """None: there is such a code already."""
        async with self._lock, self.db.session() as s:
            promo = PromoCode(code=code.upper(), days=days, max_uses=max_uses, uses=0)
            if any(same_code(promo.code, known) for known in await s.scalars(select(PromoCode.code))):
                return None
            s.add(promo)
            await s.flush()
            return promo

    async def codes(self) -> list[PromoCode]:
        async with self.db.session() as s:
            return list(await s.scalars(select(PromoCode).order_by(PromoCode.id.desc())))

    async def code(self, code_id: int) -> PromoCode | None:
        if not 0 < code_id <= MAX_ID:
            return None
        async with self.db.session() as s:
            return await s.get(PromoCode, code_id)

    async def codes_full(self) -> bool:
        async with self.db.session() as s:
            return int(await s.scalar(select(func.count(PromoCode.id))) or 0) >= MAX_CODES

    async def delete_code(self, code_id: int) -> None:
        async with self.db.session() as s:
            await s.execute(delete(PromoCode).where(PromoCode.id == code_id))

    def code_link(self, code: str) -> str | None:
        """Telegram takes only Latin letters in a /start link."""
        return self.link(CODE_PREFIX + code) if code.isascii() else None

    async def use_code(self, user: User, text: str) -> CodeResult:
        typed = {typed_code(text), typed_code("".join(text.split()))}  # the second: "GHO ST"
        async with self.pro.lock:
            wrong, last = self._wrong.get(user.telegram_id) or (0, 0.0)
            if time.monotonic() - last > WRONG_CODES_PAUSE:
                wrong = 0
            if wrong >= WRONG_CODES:
                return CodeResult("too_many")
            used = list((await self.settings.prefs(user.id)).get("code.used"))
            left = max(await self.pro.until(user.id), int(time.time()))
            async with self.db.session() as s:  # the use and the days in one piece
                known = await s.scalars(select(PromoCode).order_by(PromoCode.id.desc()))
                promo = next((item for item in known if any(same_code(item.code, code) for code in typed)), None)
                if promo is None:
                    self._wrong[user.telegram_id] = (wrong + 1, time.monotonic())
                    return CodeResult("not_found")
                code, days = promo.code, promo.days
                if any(same_code(code, had) for had in used):  # it may have been deleted and made anew with other letters
                    return CodeResult("already")
                claimed = await s.execute(
                    update(PromoCode)
                    .where(PromoCode.id == promo.id, PromoCode.uses < PromoCode.max_uses)
                    .values(uses=PromoCode.uses + 1)
                    .execution_options(synchronize_session=False)
                )
                if claimed.rowcount != 1:
                    return CodeResult("ended")
                until = left + days * 86400
                await SettingsRepo(s).set(user.id, "code.used", [*used, code][-MAX_USED_CODES:])
                await SettingsRepo(s).set(user.id, "pro.until", until)
            self.settings.forget(user.id)
            self._wrong.pop(user.telegram_id, None)
        await self.audit.log(user.id, "code.used", days=days)
        return CodeResult("ok", days, until)

    @staticmethod
    def code_answer(lang: str, result: CodeResult, text: str) -> str:
        return t(
            lang, f"code.{result.status}", code=h(typed_code(text)[:32]), days=count(lang, "day", result.days), until=_date(result.until)
        )

    async def handle_start(self, user: User, payload: str | None, created: bool) -> str | None:
        """Process a /start payload. Returns a message for the user, if any."""
        if not payload:
            return None
        await self.remember_referrer(user, payload, created)
        if not payload.startswith((GIFT_PREFIX, CODE_PREFIX)):
            return None
        prefs = await self.settings.prefs(user.id)
        lang = self.settings.resolve_language(prefs, user.language_code)
        if payload.startswith(CODE_PREFIX):
            code = payload.removeprefix(CODE_PREFIX)
            return self.code_answer(lang, await self.use_code(user, code), code)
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
