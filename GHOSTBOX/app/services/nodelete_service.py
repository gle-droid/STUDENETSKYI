"""`.nodelete`: the owner's messages come back into the chat when the other person deletes them, with a mark.

Telegram lets nobody forbid a deletion and never shows what was deleted, so the messages are kept beforehand:
in the memory only, the newest ones of a chat, and only where the mode is on. After a restart of the bot the messages
written before it do not come back. Telegram does not say who deleted a message either: one that the owner deletes by
hand returns too, after `.del` it does not.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field, replace

from aiogram.types import Message, MessageEntity

from app.i18n import t
from app.integrations.telegram import SEND_ERRORS, ChatSender
from app.services.auto_answers import AutoAnswers, is_from_bot
from app.utils.formatting import TELEGRAM_CAPTION_LIMIT, truncate
from app.utils.media import extract_media
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

TEXT_LIMIT = 4096
KEPT_PER_CHAT = 200
MAX_RETURNS = 3  # one message comes back so many times at most
AT_ONCE = 5  # of a whole chat deleted at once only the newest ones come back
PER_MINUTE = 10
NO_CAPTION = {"video_note", "sticker"}


@dataclass(frozen=True)
class Kept:
    text: str
    entities: tuple[MessageEntity, ...] = field(default=())
    media_type: str | None = None
    file_id: str = ""
    file_unique_id: str | None = None
    returns: int = 0


def kept_from(message: Message) -> Kept | None:
    """None: there is nothing to send again, or it must not be copied (a protected message)."""
    if message.has_protected_content:
        return None
    entities = tuple(message.entities or message.caption_entities or ())
    media = extract_media(message)
    if media is not None:
        return Kept(message.caption or "", entities, media.media_type, media.file_id, media.file_unique_id)
    return Kept(message.text, entities) if message.text else None


def marked(mark: str, kept: Kept, limit: int) -> tuple[str, list[MessageEntity]]:
    """The text after the mark. Bold words and links move with it; of a text that had to be cut they are left out."""
    full = f"{mark} {kept.text}"
    if len(full) > limit:
        return truncate(full, limit), []
    shift = len(f"{mark} ".encode("utf-16-le")) // 2  # Telegram counts in UTF-16 units
    return full, [entity.model_copy(update={"offset": entity.offset + shift}) for entity in kept.entities]


class NoDeleteService:
    def __init__(self, answers: AutoAnswers) -> None:
        self.answers = answers
        self._kept: RecentDict[tuple[int, int], RecentDict[int, Kept]] = RecentDict(5_000)  # (user, chat) -> by message id
        self._rate: RecentDict[tuple[int, int], deque[float]] = RecentDict(5_000)

    def keep(self, user_id: int, message: Message) -> None:
        """A message the owner typed, or its new text after an edit."""
        kept = None if is_from_bot(message) else kept_from(message)
        if kept is not None:
            self._put(user_id, message.chat.id, message.message_id, kept)

    def _put(self, user_id: int, chat_id: int, message_id: int, kept: Kept) -> None:
        key = (user_id, chat_id)
        chat = self._kept.get(key)
        if chat is None:
            chat = RecentDict(KEPT_PER_CHAT)
        chat[message_id] = kept
        self._kept[key] = chat

    def forget(self, user_id: int, chat_id: int | None = None) -> None:
        for key in [k for k in self._kept if k[0] == user_id and chat_id in (None, k[1])]:
            del self._kept[key]

    def take(self, user_id: int, chat_id: int, message_ids: Iterable[int]) -> list[Kept]:
        """The deleted messages that are known, oldest first. They are forgotten: a message is deleted once."""
        chat = self._kept.get((user_id, chat_id))
        if not chat:
            return []
        return [chat.pop(message_id) for message_id in sorted(set(message_ids)) if message_id in chat]

    def _allow(self, user_id: int, chat_id: int) -> bool:
        now = time.monotonic()
        window = self._rate.setdefault((user_id, chat_id), deque())
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= PER_MINUTE:
            return False
        window.append(now)
        return True

    async def bring_back(self, user_id: int, sender: ChatSender, reader_id: int, lang: str, deleted: Collection[Kept]) -> int:
        """Returns how many are in the chat again."""
        count = 0
        for kept in [k for k in deleted if k.returns < MAX_RETURNS][-AT_ONCE:]:
            if not self._allow(user_id, sender.chat_id):
                logger.info("nodelete rate limit hit for user=%s", user_id)
                break
            try:
                sent = await self._send(sender, reader_id, lang, kept)
            except SEND_ERRORS as exc:
                logger.info("a deleted message was not sent again: %s", exc)
                break  # the next one would be refused as well
            self._put(user_id, sender.chat_id, sent.message_id, replace(kept, returns=kept.returns + 1))
            count += 1
        return count

    async def _send(self, sender: ChatSender, reader_id: int, lang: str, kept: Kept) -> Message:
        mark = t(lang, "nodelete.mark")
        if kept.media_type is None:
            text, entities = marked(mark, kept, TEXT_LIMIT)
            self.answers.note(reader_id, text)
            return await sender.send_text(text, entities=entities)
        self.answers.note(reader_id, kept.file_unique_id)
        if kept.media_type in NO_CAPTION:
            above = t(lang, "nodelete.mark_above")
            self.answers.note(reader_id, above)
            await sender.send_text(above)
            return await sender.send_media(kept.media_type, kept.file_id)
        if not kept.text:
            return await sender.send_media(kept.media_type, kept.file_id, caption=t(lang, "nodelete.mark_media"))
        caption, entities = marked(mark, kept, TELEGRAM_CAPTION_LIMIT)
        return await sender.send_media(kept.media_type, kept.file_id, caption=caption, caption_entities=entities)
