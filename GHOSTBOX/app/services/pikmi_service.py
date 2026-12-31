"""`.pikmi`: what the owner writes turns cute right in the chat, by an edit of the message itself.

No AI: some words become cuter, some get a stutter or a long vowel, and at the end there is always a remark or what the cat does
about such a message (`pikmi_texts` knows the topics). Links, names, numbers, commands and formatted
words stay as they are. If Telegram refuses an edit, the message stays the way it was typed.
"""

from __future__ import annotations

import logging
import random
import re
from collections import deque
from collections.abc import Collection, Sequence

from aiogram.types import Message, MessageEntity

from app.integrations.telegram import SEND_ERRORS, ChatSender
from app.services.pikmi_texts import (
    CUTER,
    FACES,
    FACES_EN,
    FAMILY,
    FLIRT_EN,
    FLIRT_RU,
    GENERAL,
    HEARTS,
    SAD,
    SCHOOL,
    SERIOUS,
    SHY_START_EN,
    SHY_START_RU,
    TAILS_EN,
    TAILS_RU,
    TOPICS,
)
from app.utils.formatting import TELEGRAM_CAPTION_LIMIT
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

TEXT_LIMIT = 4096
NOT_AGAIN = 15  # a remark comes back only after so many others in the same chat
REMARKS = (*TAILS_RU, *FLIRT_RU, *TAILS_EN, *FLIRT_EN)
FLOOD_WAIT = 5  # seconds: later than that the message has been read
VOWELS = "аеёиоуыэюяaeiouy"
WORD = re.compile(r"([«\"(]*)([^\W\d_]+)([!?.,…:;)»\"]*)")  # one word and the signs around it, nothing else inside


def _units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2  # the way Telegram counts


def _cute_word(word: str, rng: random.Random) -> str:
    if (cuter := CUTER.get(word.lower())) is not None and rng.random() < 0.8:
        return cuter.upper() if word.isupper() and len(word) > 1 else cuter.capitalize() if word[0].isupper() else cuter
    chance = rng.random()
    if chance < 0.33 and len(word) >= 3:
        return f"{word[0]}-" * rng.choice((1, 1, 1, 2)) + word
    if chance < 0.45 and len(word) >= 3:
        last = max((i for i, letter in enumerate(word) if letter.lower() in VOWELS), default=None)
        if last is not None:
            return word[:last] + word[last] * 3 + word[last + 1 :]
    return word


def _reaction(text: str, rng: random.Random, avoid: Collection[str], *, russian: bool) -> str:
    """What the cat does about it, or a remark about itself. Not one of `avoid`, as long as there is another."""
    plain = next((mood for mood in (SCHOOL, FAMILY) if mood[0].search(text)), None)  # nothing flirty about these
    moods = [plain] if plain else [mood for mood in TOPICS if mood[0].search(text)]
    moods = moods or [next(mood for mood in GENERAL if mood[0].search(text))]
    lines = [f"*{line}*" for mood in moods for line in (mood[1] if russian else mood[2])]
    if plain is None and not SAD.search(text) and rng.random() < 0.3:
        lines = [*TAILS_RU, *FLIRT_RU] if russian else [*TAILS_EN, *FLIRT_EN]
    return rng.choice([line for line in lines if line not in avoid] or lines)


def cute(
    text: str, entities: Sequence[MessageEntity], rng: random.Random, limit: int = TEXT_LIMIT, avoid: Collection[str] = (), lang: str = "ru"
) -> tuple[str, list[MessageEntity]] | None:
    """The new text with its formatting, or None: only a number, bad news, or it would get too long."""
    words = re.search(r"[^\W\d_]", text) is not None
    if not text.strip() or (not words and re.search(r"\d", text)) or SERIOUS.search(text):
        return None
    made: list[str] = []
    pieces: list[tuple[int, int, int]] = []  # where a piece was, how long it was, where it is now
    was = now = 0
    total = _units(text)
    russian = re.search("[а-яё]", text, re.IGNORECASE) is not None if words else lang == "ru"
    faces = FACES if russian else FACES_EN
    if words and rng.random() < 0.25:
        made.append(rng.choice(SHY_START_RU if russian else SHY_START_EN))
        now = _units(made[0])
    for piece in re.findall(r"\s+|\S+", text):
        size = _units(piece)
        pieces.append((was, size, now))
        kept = any(entity.offset < was + size and entity.offset + entity.length > was for entity in entities)
        word = None if kept else WORD.fullmatch(piece)
        if word is not None:
            piece = word[1] + _cute_word(word[2], rng) + word[3]
            if was + size < total and rng.random() < 0.12:
                piece += f" {rng.choice(HEARTS)}"
        made.append(piece)
        was += size
        now += _units(piece)
    line = _reaction(text, rng, avoid, russian=russian)
    made.append(f" {rng.choice(HEARTS)}\n{line}" + ("" if line.startswith("*") else f" {rng.choice(faces)}"))
    full = "".join(made)
    if _units(full) > limit:
        return None

    def place(point: int, *, is_end: bool) -> int:
        for start, size, moved in pieces:
            if (start < point <= start + size) if is_end else (start <= point < start + size):
                return moved + point - start
        return now

    shifted = []
    for entity in entities:
        offset = place(entity.offset, is_end=False)
        length = place(entity.offset + entity.length, is_end=True) - offset
        shifted.append(entity.model_copy(update={"offset": offset, "length": length}))
    return full, shifted


class PikmiService:
    def __init__(self) -> None:
        self.random = random.Random()
        self._said: RecentDict[tuple[str, int], deque[str]] = RecentDict(5_000)  # (connection, chat) -> the last remarks
        self._wrote: RecentDict[tuple[str, int, int], str] = RecentDict(5_000)  # (connection, chat, message) -> the new text

    def is_own_edit(self, message: Message) -> bool:
        """Telegram may report the edit of the bot like one of the owner."""
        key = (str(message.business_connection_id), message.chat.id, message.message_id)
        return self._wrote.get(key) == (message.text or message.caption or "")

    async def on_outgoing(self, sender: ChatSender, message: Message, lang: str) -> Message | None:
        """Returns the message as it is now, None if it has not changed."""
        if message.forward_origin is not None or message.via_bot is not None:
            return None  # somebody else's words: they cannot be edited
        text, entities = message.text, message.entities
        if caption := not text:
            text, entities = message.caption, message.caption_entities
        said = self._said.setdefault((str(message.business_connection_id), message.chat.id), deque(maxlen=NOT_AGAIN))
        done = cute(text or "", entities or (), self.random, TELEGRAM_CAPTION_LIMIT if caption else TEXT_LIMIT, said, lang)
        if done is None:
            return None
        ending = done[0].rsplit("\n", 1)[1]
        said.append(next((line for line in REMARKS if ending.startswith(line)), ending))
        key = (str(message.business_connection_id), message.chat.id, message.message_id)
        self._wrote[key] = done[0]
        try:
            await (sender.edit_caption if caption else sender.edit_text)(message.message_id, *done)
        except SEND_ERRORS as exc:
            del self._wrote[key]
            logger.info(".pikmi: the message stays as it is: %s", exc)
            return None
        names = ("caption", "caption_entities") if caption else ("text", "entities")
        return message.model_copy(update=dict(zip(names, done, strict=True)))
