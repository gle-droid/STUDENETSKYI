"""An honest answer when the other person asks whether a bot is writing."""

from __future__ import annotations

import re

from app.i18n import t
from app.services.context_cache import CachedMessage

# "Is it you or a bot?" is answered by the code: a model playing the owner says "it is me" too often.
_BOT = r"(?:бот|робот|нейро\w*|нейронк\w*|ии|автоответчик|чат\s?гпт|гпт|chat\s?gpt|gpt|ai|bot)"
_WHO = r"(?:ты|вы|это|тут|мне|you|this|it)"
_ASKS_IF_BOT = re.compile(rf"\b{_WHO}\b.{{0,40}}\b{_BOT}\b|\b{_BOT}\b.{{0,20}}(?:\b{_WHO}\b|\?)", re.IGNORECASE)


def asks_if_bot(text: str) -> bool:
    return len(text) <= 200 and _ASKS_IF_BOT.search(text) is not None


def bot_question_answer(batch: list[CachedMessage]) -> str | None:
    """The honest answer when the other person asks whether a bot is writing."""
    if not any(asks_if_bot(item.text) for item in batch):
        return None
    english = not re.search("[а-яёіїєґ]", " ".join(item.text for item in batch), re.IGNORECASE)
    return t("en" if english else "ru", "role.is_bot")
