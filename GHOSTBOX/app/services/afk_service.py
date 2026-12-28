"""`.afk`: the owner is away. Everybody who writes gets one answer; when the owner is back, they see who it was.

It is one state for the whole account, so it is a setting and not a mode of a chat. Only names and numbers of messages are
kept, not the messages, and only until the owner is back.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.types import Message

from app.i18n import count, t
from app.integrations.telegram import SEND_ERRORS, ChatSender, notify_user
from app.services.audit import AuditLog
from app.services.auto_answers import AutoAnswers
from app.services.settings_service import Prefs, SettingsService
from app.services.user_service import UserService
from app.utils.formatting import h, truncate
from app.utils.media import extract_media, message_type

logger = logging.getLogger(__name__)

AFK = "afk"  # the setting and the feature
CLOSED_CHATS = frozenset({777000, 42777})  # Telegram itself: login codes and notices
MAX_CHATS = 1000  # nobody new is answered after that: there would be no way to remember that they had their answer
SHOWN = 30  # people in the summary
NAME_LENGTH = 64
GOODBYE = 120  # seconds after `.afk`: the owner still says «good night» to people, and that is not coming back


def now() -> float:
    return time.time()


def clock(until: float, tz: str) -> str:
    moment = datetime.fromtimestamp(until, ZoneInfo(tz))
    return f"{moment.hour}:{moment:%M}"


def _says_something(message: Message) -> bool:
    """Not a notice of Telegram, e.g. about a pinned message or a new theme."""
    return bool(message.text) or extract_media(message) is not None or message_type(message) != "text"


class AfkService:
    def __init__(self, bot: Bot, settings: SettingsService, users: UserService, answers: AutoAnswers, audit: AuditLog) -> None:
        self.bot = bot
        self.settings = settings
        self.users = users
        self.answers = answers
        self.audit = audit

    async def start(self, user_id: int, reason: str, until: float | None, since: float) -> None:
        """Switched on again, it answers everybody again. Who has written so far is not forgotten."""

        def begin(state: dict[str, Any]) -> dict[str, Any]:
            chats = {key: [name, messages, False] for key, (name, messages, _) in state.get("chats", {}).items()}
            return {"since": int(since), "until": int(until or 0), "reason": reason, "chats": chats}

        await self.settings.change(user_id, AFK, begin)

    async def stop(self, user_id: int, *, only_over: bool = False) -> dict[str, Any]:
        """Returns the state as it was: empty if it was off already, so of two calls at once only one gets it."""
        before: dict[str, Any] = {}

        def end(state: dict[str, Any]) -> dict[str, Any]:
            nonlocal before
            if only_over and not 0 < state.get("until", 0) <= now():
                return state
            before = state
            return {}

        await self.settings.change(user_id, AFK, end)
        return before

    # ------------------------------------------------------------------ the owner is back
    async def owner_wrote(self, user_id: int, telegram_id: int, prefs: Prefs, lang: str, message: Message | None = None) -> None:
        """`message` is None when the owner has answered through the bot."""
        state = prefs.get(AFK)
        if not state:
            return
        # Telegram's own "away" and greeting messages and scheduled ones look like the owner's.
        if message is not None and message.is_from_offline:
            return
        moment = message.date.timestamp() if message is not None else now()
        if moment < state["since"] + GOODBYE:
            return
        await self.back(user_id, telegram_id, lang, why="wrote")

    async def back(self, user_id: int, telegram_id: int, lang: str, *, why: str = "command") -> bool:
        """Switch it off and tell who wrote. False: it was off."""
        state = await self.stop(user_id)
        if state:
            await self._tell(user_id, telegram_id, lang, state, why)
        return bool(state)

    async def end_in_time(self) -> int:
        """A periodic job: `.afk … до 9:00`. Returns how many people it ended for."""
        ended = 0
        for user_id, state in (await self.settings.of_everyone(AFK)).items():
            if not state or not 0 < state["until"] <= now():
                continue
            user = await self.users.get(user_id)
            state = await self.stop(user_id, only_over=True)
            if user is None or not state:
                continue
            ended += 1
            prefs = await self.settings.prefs(user_id)
            await self._tell(user_id, user.telegram_id, self.settings.resolve_language(prefs, user.language_code), state, "time")
        return ended

    async def _tell(self, user_id: int, telegram_id: int, lang: str, state: dict[str, Any], why: str) -> None:
        people = sorted(state["chats"].values(), key=lambda person: -person[1])
        self.audit.note(user_id, "afk.off", why=why, people=len(people))
        off = t(lang, "afk.off_wrote" if why == "wrote" else "afk.off")
        if not people:
            await notify_user(self.bot, telegram_id, f"{off} {t(lang, 'afk.back_nobody')}")
            return
        lines = [f"• {h(name)}: {count(lang, 'message', messages)}" for name, messages, _ in people[:SHOWN]]
        if len(people) > SHOWN:
            lines.append(t(lang, "afk.more", count=len(people) - SHOWN))
        await notify_user(self.bot, telegram_id, f"{off} {t(lang, 'afk.back', people=chr(10).join(lines))}")

    # ------------------------------------------------------------------ somebody writes
    async def on_incoming(
        self, user_id: int, prefs: Prefs, lang: str, sender: ChatSender, message: Message, title: str, *, answered: bool = False
    ) -> bool:
        """True: this message has got its answer, the other automatic modes leave it. `answered`: only count it."""
        state = prefs.get(AFK)
        chat_id = message.chat.id
        if not state or not prefs.feature_on(AFK) or chat_id in CLOSED_CHATS or not _says_something(message):
            return False
        if message.date.timestamp() < state["since"] or 0 < state["until"] <= now():
            return False
        key, first = str(chat_id), False

        def with_message(current: dict[str, Any]) -> dict[str, Any]:
            nonlocal state, first
            state = current
            chats = current.get("chats", {})
            if not current or (key not in chats and len(chats) >= MAX_CHATS):
                return current
            _, messages, told = chats.get(key, ("", 0, False))
            first = not told and not answered
            return {**current, "chats": {**chats, key: [truncate(title, NAME_LENGTH), messages + 1, told or first]}}

        await self.settings.change(user_id, AFK, with_message)
        if not first:
            return False
        text = self.answer(lang, state, str(prefs.get("timezone")))
        self.answers.note(chat_id, text)
        try:
            await sender.send_text(text)
        except SEND_ERRORS as exc:
            logger.warning("the away answer did not go: %s", exc)
            await self.settings.change(user_id, AFK, lambda current: self._not_answered(current, key))
        else:
            self.audit.note(user_id, "afk.answer", chat_id=chat_id)
        return True

    @staticmethod
    def _not_answered(state: dict[str, Any], key: str) -> dict[str, Any]:
        """The next message of this person tries again."""
        if key not in state.get("chats", {}):
            return state
        return {**state, "chats": {**state["chats"], key: [*state["chats"][key][:2], False]}}

    @staticmethod
    def answer(lang: str, state: dict[str, Any], tz: str) -> str:
        reason = state["reason"]
        end = "" if reason.endswith((".", "!", "?", "…")) else "."
        text = t(lang, "afk.answer_reason", reason=reason + end) if reason else t(lang, "afk.answer")
        return f"{text} {t(lang, 'afk.answer_until', time=clock(state['until'], tz))}" if state["until"] else text
