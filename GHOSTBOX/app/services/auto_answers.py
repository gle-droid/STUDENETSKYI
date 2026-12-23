"""What the automatic modes (echo, Socrates, roast, bull) have written lately.

When both people in a chat use GHOSTBOX, an answer written for one of them comes to the other one as an ordinary
message: Telegram does not say that a bot wrote it. Two automatic modes would then answer each other until the daily
AI limits of both people are used up. So the automatic modes of the reader leave such a message without an answer.
Everything else (archives, anti-delete, ghost mode) treats it like any other message.
"""

from __future__ import annotations

import time

from aiogram.types import Message

from app.utils.media import extract_media
from app.utils.recent import RecentDict

REMEMBER_SECONDS = 300.0  # longer than an update is on its way, even when the bot has a lot to do


def is_from_bot(message: Message) -> bool:
    """A bot answers everything it gets: an automatic mode and a bot would never stop talking either."""
    return message.from_user is not None and message.from_user.is_bot


def _content(message: Message) -> str | None:
    if message.text:
        return message.text
    media = extract_media(message)
    return media.file_unique_id if media is not None else None


class AutoAnswers:
    def __init__(self) -> None:
        self._written: RecentDict[tuple[int, int], tuple[int, float]] = RecentDict(20_000)  # -> (how many times, valid until)

    @staticmethod
    def _key(reader_id: int, content: str) -> tuple[int, int]:
        """The hash is enough to recognise a text: the texts themselves are not kept. Telegram cuts off the spaces around them."""
        return reader_id, hash(" ".join(content.split()))

    def note(self, reader_id: int, content: str | None) -> None:
        """Called before the message is sent: it may reach the other person sooner than Telegram's answer reaches the bot."""
        if not content:
            return
        key = self._key(reader_id, content)
        times, until = self._written.get(key, (0, 0.0))
        now = time.monotonic()
        self._written[key] = (times + 1 if until > now else 1, now + REMEMBER_SECONDS)

    def note_copy(self, reader_id: int, message: Message) -> None:
        self.note(reader_id, _content(message))

    def take(self, reader_id: int, message: Message) -> bool:
        """Is this incoming message such an answer? Each one counts once: the same words typed by the person later get an answer."""
        content = _content(message)
        if not content:
            return False
        key = self._key(reader_id, content)
        times, until = self._written.pop(key, (0, 0.0))
        if until <= time.monotonic():
            return False
        if times > 1:
            self._written[key] = (times - 1, until)
        return True
