"""`.recap`: the week of one chat in numbers.

Messages are counted as they come and are not kept: what is written down is how many there were, how fast the answers came
and which emoji people used. A day of a chat is one row. The rows wait in memory and are saved together twice a minute.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError, TelegramServerError
from aiogram.types import BufferedInputFile, InlineKeyboardMarkup, Message
from sqlalchemy import delete, select

from app.database.database import Database
from app.database.models import ChatDay, User
from app.i18n import t
from app.integrations.telegram import FloodWaitTooLong, call_with_retry
from app.keyboards.callbacks import RecapCb
from app.keyboards.common import SUCCESS, btn
from app.services.business_service import BusinessService
from app.services.pro_service import ProService
from app.services.settings_service import Prefs, SettingsService
from app.ui.recap_card import Card, draw, drawable
from app.utils.formatting import h
from app.utils.locks import KeyedLock

logger = logging.getLogger(__name__)

RECAP = "recap"  # the feature
WEEK = 7
KEEP_DAYS = 60
NEW_CONVERSATION = 6 * 3600  # seconds of silence: what comes after them begins a conversation and is not a slow answer
NIGHT = range(0, 5)  # hours
MIN_MESSAGES = 10
WEEKLY_MESSAGES = 30  # a quiet week is not worth a message
WEEKLY_HOURS = range(18, 22)  # on Sunday, in the person's own time
MAX_EMOJI = 40  # different ones in a day
EMOJI_IN_MESSAGE = 20  # a wall of the same emoji is not two hundred feelings
IDLE = 3600.0  # seconds before a chat leaves the memory
CLOSED_CHATS = frozenset({777000, 42777})

# The first character of an emoji; its colour of skin and what is joined to it do not make another one.
EMOJI_RE = re.compile(
    r"([\U0001F300-\U0001F3FA\U0001F400-\U0001F64F\U0001F680-\U0001F6FF\U0001F7E0-\U0001F7EB\U0001F900-\U0001FAFF⌚⌛⏩-⏳☔☕♈-♓⚡⚽⚾⛄⛔⛪⛽✅✊✋✨❌❎❓-❕❗⭐⭕]"
    r"|[\u2190-\u2BFF](?=\uFE0F))\uFE0F?[\U0001F3FB-\U0001F3FF]?(?:\u200D[\u2190-\U0001FAFF]\uFE0F?[\U0001F3FB-\U0001F3FF]?)*"
)


def emojis(text: str) -> list[str]:
    return EMOJI_RE.findall(text)[:EMOJI_IN_MESSAGE]


def first_word(name: str) -> str:
    """The first name is enough: the picture may be shown to anybody."""
    return next((word for word in name.split() if drawable(word)), name)


def empty() -> dict[str, Any]:
    """`w`: messages, `n`: at night, `s`: conversations begun, `a`: answers and their seconds; first of the owner, then of the other one."""
    return {"w": [0, 0], "n": 0, "s": [0, 0], "a": [[0, 0], [0, 0]], "v": [0, 0], "e": {}, "last": [0, 0]}


@dataclass
class _Day:
    day: date
    numbers: dict[str, Any]
    used: float = 0.0


@dataclass
class Recap:
    days: int  # that were counted, up to a week
    start: date
    end: date
    written: tuple[int, int]
    by_day: list[tuple[date, int]]
    night: int
    starts: tuple[int, int]
    speed: tuple[float | None, float | None]  # seconds to an answer, on average
    voices: int
    voice_seconds: int
    emoji: Counter[str] = field(default_factory=Counter)
    streak: int = 0
    before: int | None = None  # messages in the week before, if all of it was counted

    @property
    def total(self) -> int:
        return sum(self.written)

    @property
    def change(self) -> int | None:
        """Per cent."""
        return round((self.total / self.before - 1) * 100) if self.before else None

    def title(self) -> tuple[str, dict[str, Any]]:
        """The name of the week and what it is for: the first that fits, from the rare to the ordinary."""
        total, (mine, theirs) = self.total, self.speed
        both = None not in self.speed
        slow, fast = (max(mine, theirs), min(mine, theirs)) if mine is not None and theirs is not None else (0.0, 0.0)
        best = max(number for _, number in self.by_day)
        active = sum(1 for _, number in self.by_day if number)
        change = self.change
        rules: tuple[tuple[str, bool, dict[str, Any]], ...] = (
            ("voice", self.voices >= 20 and self.voice_seconds >= 1200, {"n": self.voices}),
            ("night", self.night >= 20 and self.night >= total * 0.25, {"n": self.night}),
            ("tortoise", both and fast <= 180 and slow >= 1200 and slow >= fast * 10, {"n": round(slow / max(fast, 1))}),
            ("monologue", total >= 30 and max(self.written) >= total * 0.75, {"n": round(max(self.written) * 100 / total)}),
            ("glued", both and slow <= 120 and total >= 200, {}),
            ("ignore", both and fast >= 3600, {}),
            ("burst", active >= 3 and best >= total * 0.5, {"n": best}),
            ("faster", change is not None and change >= 100, {}),
            ("quieter", change is not None and change <= -50, {}),
            ("emoji", sum(self.emoji.values()) >= total * 0.6, {"n": sum(self.emoji.values())}),
            ("machine", total >= 1000, {"n": total}),
            ("friends", self.streak >= 30, {"n": self.streak}),
            ("wave", total >= 50 and abs(self.written[0] - self.written[1]) <= total * 0.06, {}),
            ("every_day", active == WEEK, {}),
            ("start", self.days < WEEK, {}),
            ("rare", active <= 2, {"n": active}),
        )
        return next(((key, params) for key, fits, params in rules if fits), ("quiet", {}))


def build(rows: dict[date, dict[str, Any]], today: date) -> Recap | None:
    """None: there is nothing in the last seven days."""
    begins = today - timedelta(days=WEEK - 1)
    first = min((day for day in rows), default=today)
    start = max(begins, first)
    span = [start + timedelta(days=n) for n in range((today - start).days + 1)]
    week = [rows[day] for day in span if day in rows]
    if not week:
        return None

    def pair(key: str) -> tuple[int, int]:
        return sum(row[key][0] for row in week), sum(row[key][1] for row in week)

    def speed(who: int) -> float | None:
        answers = sum(row["a"][who][0] for row in week)
        return sum(row["a"][who][1] for row in week) / answers if answers else None

    emoji: Counter[str] = Counter()
    for row in week:
        emoji.update(row["e"])
    streak, day = 0, today if today in rows and all(rows[today]["w"]) else today - timedelta(days=1)
    while day in rows and all(rows[day]["w"]):
        streak, day = streak + 1, day - timedelta(days=1)
    earlier = [begins - timedelta(days=n) for n in range(1, WEEK + 1)]
    voices, voice_seconds = pair("v")
    return Recap(
        days=len(span),
        start=start,
        end=today,
        written=pair("w"),
        by_day=[(day, sum(rows[day]["w"]) if day in rows else 0) for day in (begins + timedelta(days=n) for n in range(WEEK))],
        night=sum(row["n"] for row in week),
        starts=pair("s"),
        speed=(speed(0), speed(1)),
        voices=voices,
        voice_seconds=voice_seconds,
        emoji=emoji,
        streak=streak,
        before=sum(sum(rows[day]["w"]) for day in earlier if day in rows) if first <= earlier[-1] else None,
    )


class RecapService:
    def __init__(self, bot: Bot, db: Database, settings: SettingsService, business: BusinessService, pro: ProService) -> None:
        self.bot = bot
        self.db = db
        self.settings = settings
        self.business = business
        self.pro = pro
        self._days: dict[tuple[int, int], _Day] = {}
        self._unsaved: dict[tuple[int, int, date], dict[str, Any]] = {}
        self._loading = KeyedLock()
        self._saving = asyncio.Lock()
        self._drawing = asyncio.Semaphore(1)  # a card takes the processor for a moment

    # ------------------------------------------------------------------ counting
    async def count(self, user_id: int, prefs: Prefs, message: Message, outgoing: bool) -> None:
        chat_id = message.chat.id
        if not prefs.feature_on(RECAP) or chat_id in CLOSED_CHATS or (message.from_user is not None and message.from_user.is_bot):
            return
        moment = message.date.astimezone(ZoneInfo(str(prefs.get("timezone"))))
        async with self._loading.of((user_id, chat_id)):
            kept = self._days.get((user_id, chat_id)) or await self._load(user_id, chat_id)
            if kept is None or moment.date() > kept.day:
                kept = _Day(moment.date(), {**empty(), "last": list(kept.numbers["last"]) if kept else [0, 0]})
            self._days[(user_id, chat_id)] = kept
            kept.used = time.monotonic()
            self._add(kept.numbers, message, outgoing, moment)
            self._unsaved[(user_id, chat_id, kept.day)] = kept.numbers

    @staticmethod
    def _add(numbers: dict[str, Any], message: Message, outgoing: bool, moment: datetime) -> None:
        who, at = 0 if outgoing else 1, int(moment.timestamp())
        last_at, last_who = numbers["last"]
        gap = max(at - last_at, 0)
        if gap >= NEW_CONVERSATION:
            numbers["s"][who] += 1
        elif last_who != who:
            answers = numbers["a"][who]
            answers[0] += 1
            answers[1] += gap
        numbers["last"] = [max(at, last_at), who]
        numbers["w"][who] += 1
        numbers["n"] += moment.hour in NIGHT
        if message.voice:
            numbers["v"][0] += 1
            numbers["v"][1] += message.voice.duration
        used = emojis(message.text or message.caption or (message.sticker.emoji if message.sticker else None) or "")
        for emoji in used:
            if emoji in numbers["e"] or len(numbers["e"]) < MAX_EMOJI:
                numbers["e"][emoji] = numbers["e"].get(emoji, 0) + 1

    async def _load(self, user_id: int, chat_id: int) -> _Day | None:
        async with self.db.session() as s:
            query = select(ChatDay).where(ChatDay.user_id == user_id, ChatDay.chat_id == chat_id).order_by(ChatDay.day.desc()).limit(1)
            row = await s.scalar(query)
        return _Day(row.day, {**empty(), **row.numbers}) if row is not None else None

    async def save(self) -> int:
        """A periodic job, and the last thing before the bot stops. Returns how many rows were written."""
        async with self._saving:
            unsaved, self._unsaved = self._unsaved, {}
            if unsaved:
                try:
                    async with self.db.session() as s:
                        people = set(await s.scalars(select(User.id).where(User.id.in_({key[0] for key in unsaved}))))
                        for (user_id, chat_id, day), numbers in unsaved.items():
                            if user_id in people:  # «delete my data» may have come in between
                                await s.merge(ChatDay(user_id=user_id, chat_id=chat_id, day=day, numbers=dict(numbers)))
                except Exception:
                    self._unsaved = {**unsaved, **self._unsaved}
                    raise
            old = time.monotonic() - IDLE
            for key in [key for key, kept in self._days.items() if kept.used < old and (*key, kept.day) not in self._unsaved]:
                del self._days[key]
        return len(unsaved)

    async def erase(self, user_id: int, chat_id: int | None = None) -> None:
        """The numbers of a person, or of one of their chats: from the memory and from the database."""

        def theirs(key: tuple[int, ...]) -> bool:
            return key[0] == user_id and chat_id in (None, key[1])

        async with self._saving:
            self._days = {key: kept for key, kept in self._days.items() if not theirs(key)}
            self._unsaved = {key: numbers for key, numbers in self._unsaved.items() if not theirs(key)}
            query = delete(ChatDay).where(ChatDay.user_id == user_id)
            async with self.db.session() as s:
                await s.execute(query if chat_id is None else query.where(ChatDay.chat_id == chat_id))

    async def purge(self) -> int:
        async with self.db.session() as s:
            result = await s.execute(delete(ChatDay).where(ChatDay.day < datetime.now(UTC).date() - timedelta(days=KEEP_DAYS)))
            return int(result.rowcount or 0)

    # ------------------------------------------------------------------ the card
    async def of_chat(self, user_id: int, chat_id: int, tz: str) -> Recap | None:
        await self.save()
        async with self.db.session() as s:
            rows = await s.scalars(select(ChatDay).where(ChatDay.user_id == user_id, ChatDay.chat_id == chat_id))
            days = {row.day: {**empty(), **row.numbers} for row in rows}
        return build(days, datetime.now(ZoneInfo(tz)).date())

    async def picture(self, lang: str, recap: Recap, names: tuple[str, str]) -> BufferedInputFile:
        async with self._drawing:
            data = await asyncio.to_thread(draw, Card(lang, recap, names))
        return BufferedInputFile(data, filename="recap.png")

    # ------------------------------------------------------------------ on Sunday evening
    async def weekly(self) -> int:
        """The card of the busiest chat, to its owner only. Returns how many were sent."""
        since = datetime.now(UTC).date() - timedelta(days=WEEK)
        async with self.db.session() as s:
            query = select(User.id, User.telegram_id, User.language_code, User.first_name).where(User.is_blocked.is_(False))
            people = (await s.execute(query.where(User.id.in_(select(ChatDay.user_id).where(ChatDay.day >= since))))).all()
        sent = 0
        for user_id, telegram_id, language_code, first_name in people:
            prefs = await self.settings.prefs(user_id)
            tz = str(prefs.get("timezone"))
            here = datetime.now(ZoneInfo(tz))
            today = here.date().isoformat()
            if here.weekday() != 6 or here.hour not in WEEKLY_HOURS or prefs.get("recap.told") == today:
                continue
            if (
                not (prefs.get("recap.weekly") and prefs.get("notifications"))
                or not prefs.feature_on(RECAP)
                or not await self.pro.has_access(user_id, telegram_id)
            ):
                continue
            chat_id = await self._busiest(user_id, here.date())
            chat = await self.business.get_chat(user_id, chat_id) if chat_id is not None else None
            recap = await self.of_chat(user_id, chat_id, tz) if chat_id is not None else None
            if chat is not None and recap is not None and chat.is_allowed and recap.total >= WEEKLY_MESSAGES:
                lang = self.settings.resolve_language(prefs, language_code)
                name = first_word(chat.chat_title or "")
                photo = await self.picture(lang, recap, (first_word(first_name or ""), name))
                text = t(lang, "recap.weekly", name=h(name))
                send = partial(self.bot.send_photo, telegram_id, photo, caption=text, reply_markup=self.markup(lang, chat.chat_id))
                try:
                    await call_with_retry(send)
                    sent += 1
                except (TelegramNetworkError, TelegramServerError, FloodWaitTooLong) as exc:
                    logger.warning("the weekly cards are put off, Telegram is not available: %s", exc)
                    break  # the next run goes on from this person
                except TelegramAPIError as exc:
                    logger.info("cannot send user %s the weekly card: %s", user_id, exc)
            await self.settings.set(user_id, "recap.told", today)
        if sent:
            logger.info("weekly cards sent: %s", sent)
        return sent

    async def _busiest(self, user_id: int, today: date) -> int | None:
        await self.save()
        begins = today - timedelta(days=WEEK - 1)
        async with self.db.session() as s:
            rows = await s.execute(select(ChatDay.chat_id, ChatDay.numbers).where(ChatDay.user_id == user_id, ChatDay.day >= begins))
            totals: Counter[int] = Counter()
            for chat_id, numbers in rows:
                if all(numbers["w"]):  # both have written
                    totals[chat_id] += sum(numbers["w"])
        return totals.most_common(1)[0][0] if totals else None

    @staticmethod
    def markup(lang: str, chat_id: int) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [btn(t(lang, "recap.btn_send"), RecapCb(action="send", chat_id=chat_id).pack(), SUCCESS)],
                [btn(t(lang, "recap.btn_off"), RecapCb(action="off").pack())],
            ]
        )
