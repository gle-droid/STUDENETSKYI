"""«Избранное»: messages the owner saves on purpose with `.save` (reply to a message).

Only what the owner explicitly picks is stored: text, the media file_id Telegram gave the bot,
author and chat name. Messages with protected content are refused — the sender turned saving
off, and GHOSTBOX respects that.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from aiogram import Bot
from aiogram.types import Message
from sqlalchemy import delete, func, or_, select

from app.database.database import Database
from app.database.models import SavedItem
from app.integrations.telegram import call_with_retry
from app.utils.formatting import display_name, h
from app.utils.media import extract_media, message_text

MAX_ITEMS = 500
MAX_TEXT = 4000
TAG_RE = re.compile(r"^#?([\w-]{1,32})$", re.UNICODE)
SENDABLE = {"photo", "video", "animation", "document", "audio", "voice", "video_note", "sticker"}


class SaveRefused(Exception):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


@dataclass(frozen=True)
class SaveSource:
    chat_id: int
    chat_title: str


def parse_tag(value: str) -> str | None:
    match = TAG_RE.match(value.strip())
    return match.group(1).lower() if match else None


def author_of(message: Message) -> str:
    origin = message.forward_origin
    if origin is not None:
        for attr in ("sender_user", "sender_chat", "chat"):
            obj = getattr(origin, attr, None)
            if obj is not None:
                return getattr(obj, "title", None) or display_name(obj.first_name, obj.last_name, obj.username)
        name = getattr(origin, "sender_user_name", None)
        if name:
            return name
    if message.from_user is not None:
        person = message.from_user
        return display_name(person.first_name, person.last_name, person.username)
    if message.sender_chat is not None:
        return message.sender_chat.title or ""
    return ""


class SavedService:
    def __init__(self, db: Database, bot: Bot) -> None:
        self.db = db
        self.bot = bot

    async def add(self, user_id: int, source: SaveSource, message: Message, tag: str | None) -> SavedItem:
        if message.has_protected_content:
            raise SaveRefused("save.protected")
        media = extract_media(message)
        text = message_text(message)
        if media is None and not text:
            raise SaveRefused("save.nothing")
        async with self.db.session() as s:
            count = int(await s.scalar(select(func.count(SavedItem.id)).where(SavedItem.user_id == user_id)) or 0)
            if count >= MAX_ITEMS:
                raise SaveRefused("save.full")
            item = SavedItem(
                user_id=user_id,
                chat_id=source.chat_id,
                chat_title=source.chat_title[:256],
                author=author_of(message)[:256],
                text=(text or None) and text[:MAX_TEXT],
                media_type=media.media_type if media else None,
                file_id=media.file_id if media else None,
                tag=tag,
                message_date=message.date,
            )
            s.add(item)
            await s.flush()
            s.expunge(item)
            return item

    async def search(self, user_id: int, query: str | None = None, limit: int = 15) -> list[SavedItem]:
        stmt = select(SavedItem).where(SavedItem.user_id == user_id)
        if query:
            tag = parse_tag(query) if query.startswith("#") else None
            if tag:
                stmt = stmt.where(SavedItem.tag == tag)
            else:
                like = f"%{query.lower()}%"
                stmt = stmt.where(
                    or_(
                        func.lower(SavedItem.text).like(like),
                        func.lower(SavedItem.author).like(like),
                        func.lower(SavedItem.chat_title).like(like),
                        SavedItem.tag == query.lower(),
                    )
                )
        stmt = stmt.order_by(SavedItem.created_at.desc(), SavedItem.id.desc()).limit(limit)
        async with self.db.session() as s:
            return list((await s.scalars(stmt)).all())

    async def get(self, user_id: int, item_id: int) -> SavedItem | None:
        async with self.db.session() as s:
            return await s.scalar(select(SavedItem).where(SavedItem.user_id == user_id, SavedItem.id == item_id))

    async def remove(self, user_id: int, item_id: int) -> bool:
        async with self.db.session() as s:
            result = await s.execute(delete(SavedItem).where(SavedItem.user_id == user_id, SavedItem.id == item_id))
            return bool(result.rowcount)

    async def count(self, user_id: int) -> int:
        async with self.db.session() as s:
            return int(await s.scalar(select(func.count(SavedItem.id)).where(SavedItem.user_id == user_id)) or 0)

    async def send(self, chat_id: int, item: SavedItem, header: str) -> None:
        """Send the saved message to `chat_id`: media with the header as caption, or header + text."""
        if item.media_type in SENDABLE and item.file_id:
            caption = header if not item.text else f"{header}\n\n{h(item.text[:800])}"
            cap: dict[str, Any] = {"caption": caption[:1024], "parse_mode": "HTML"}
            senders: dict[str, Callable[[], Awaitable[Message]]] = {
                "photo": lambda: self.bot.send_photo(chat_id=chat_id, photo=item.file_id, **cap),
                "video": lambda: self.bot.send_video(chat_id=chat_id, video=item.file_id, **cap),
                "animation": lambda: self.bot.send_animation(chat_id=chat_id, animation=item.file_id, **cap),
                "document": lambda: self.bot.send_document(chat_id=chat_id, document=item.file_id, **cap),
                "audio": lambda: self.bot.send_audio(chat_id=chat_id, audio=item.file_id, **cap),
                "voice": lambda: self.bot.send_voice(chat_id=chat_id, voice=item.file_id, **cap),
            }
            if item.media_type in senders:
                await call_with_retry(senders[item.media_type], max_flood_wait=30)
                return
            # Video notes and stickers take no caption: header first, then the media itself.
            await call_with_retry(lambda: self.bot.send_message(chat_id=chat_id, text=header, parse_mode="HTML"), max_flood_wait=30)
            if item.media_type == "video_note":
                await call_with_retry(lambda: self.bot.send_video_note(chat_id=chat_id, video_note=item.file_id), max_flood_wait=30)
            else:
                await call_with_retry(lambda: self.bot.send_sticker(chat_id=chat_id, sticker=item.file_id), max_flood_wait=30)
            return
        body = f"{header}\n\n{h(item.text or '')}"
        await call_with_retry(lambda: self.bot.send_message(chat_id=chat_id, text=body[:4096], parse_mode="HTML"), max_flood_wait=30)
