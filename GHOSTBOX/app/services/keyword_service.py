"""`.auto`: the owner's own answers to words. One list for the whole account, it works in every private chat of the bot."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from aiogram.types import Message

from app.integrations.telegram import SEND_ERRORS, ChatSender
from app.services.afk_service import CLOSED_CHATS
from app.services.auto_answers import AutoAnswers
from app.services.banwords import find_banned
from app.services.settings_service import Prefs, SettingsService
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

AUTO = "auto"  # the setting and the feature
MAX_RULES = 30
MAX_ANSWER = 1000
AT_ONCE = 3  # answers to one message
PAUSE = 60.0  # the same answer in the same chat


def now() -> float:
    return time.monotonic()


@dataclass(frozen=True)
class Rule:
    words: tuple[str, ...]  # like the words of `.ban`: whole words, phrases or `начало*`
    answer: str


class ListIsFullError(Exception):
    pass


def unpack(state: dict[str, Any]) -> list[Rule]:
    return [Rule(tuple(words.split(", ")), answer) for words, answer in state["rules"]]


def pack(on: bool, rules: list[Rule]) -> dict[str, Any]:
    return {"on": on and bool(rules), "rules": [[", ".join(rule.words), rule.answer] for rule in rules]}


class KeywordService:
    def __init__(self, settings: SettingsService, answers: AutoAnswers) -> None:
        self.settings = settings
        self.answers = answers
        self._answered: RecentDict[tuple[int, int, str], float] = RecentDict(20_000)  # -> when it was sent

    async def add(self, user_id: int, new: Rule) -> list[Rule]:
        """The words of the new rule leave the older ones. Returns the list; raises `ListIsFullError`."""

        def change(state: dict[str, Any]) -> dict[str, Any]:
            rules = []
            for rule in unpack(state):
                if words := tuple(word for word in rule.words if word not in new.words):
                    rules.append(Rule(words, rule.answer))
            if len(rules) >= MAX_RULES:
                raise ListIsFullError
            return pack(True, [*rules, new])

        return unpack(await self.settings.change(user_id, AUTO, change))

    async def remove(self, user_id: int, word: str) -> Rule | None:
        """The whole rule with this word goes."""
        found: Rule | None = None

        def change(state: dict[str, Any]) -> dict[str, Any]:
            nonlocal found
            rules = unpack(state)
            found = next((rule for rule in rules if word in rule.words), None)
            return pack(state["on"], [rule for rule in rules if rule is not found])

        await self.settings.change(user_id, AUTO, change)
        return found

    async def switch(self, user_id: int, on: bool) -> tuple[bool, list[Rule]]:
        """Was it on, and the list, which stays."""
        was = False

        def change(state: dict[str, Any]) -> dict[str, Any]:
            nonlocal was
            was = state["on"]
            return pack(on, unpack(state))

        state = await self.settings.change(user_id, AUTO, change)
        return was, unpack(state)

    async def clear(self, user_id: int) -> None:
        await self.settings.set(user_id, AUTO, pack(False, []))

    async def on_incoming(self, user_id: int, prefs: Prefs, sender: ChatSender, message: Message) -> bool:
        """True: the message has a word from the list (its answer may have come less than a minute ago)."""
        state, chat_id = prefs.get(AUTO), message.chat.id
        if not state["on"] or not prefs.feature_on(AUTO) or chat_id in CLOSED_CHATS:
            return False
        text = message.text or message.caption
        found = [rule.answer for rule in unpack(state) if find_banned(text, list(rule.words))]
        if not found:
            return False
        moment = now()
        fresh = [answer for answer in found if moment - self._answered.get((user_id, chat_id, answer), -PAUSE) >= PAUSE][:AT_ONCE]
        if not fresh:
            return True
        for answer in fresh:
            self._answered[(user_id, chat_id, answer)] = moment
        reply = "\n\n".join(fresh)
        self.answers.note(chat_id, reply)
        try:
            await sender.send_text(reply)
        except SEND_ERRORS as exc:
            logger.warning("the answer to a word did not go: %s", exc)
            for answer in fresh:
                self._answered.pop((user_id, chat_id, answer), None)
        return True
