"""`.antidelete`: when a stored message is deleted (or edited), send its copy to the owner.

Telegram only tells the bot *which* message ids were deleted (`deleted_business_messages`),
never their content — so only messages GHOSTBOX stored before deletion can be restored.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import FSInputFile, InputFile, Message

from app.database.models import MediaFile, StoredMessage
from app.i18n import t
from app.integrations.telegram import FloodWaitTooLong, call_with_retry, notify_user
from app.services.message_store import EditResult, MessageStore
from app.services.settings_service import Prefs
from app.utils.formatting import TELEGRAM_CAPTION_LIMIT, fmt_datetime, h, truncate

logger = logging.getLogger(__name__)

NOTICE_TEXT_LIMIT = 3300


def author_label(row: StoredMessage) -> str:
    name = row.sender_name or (str(row.sender_id) if row.sender_id else "?")
    if row.sender_username:
        return f"{h(name)} (@{h(row.sender_username)})"
    return h(name)


class AntideleteService:
    def __init__(self, bot: Bot, store: MessageStore) -> None:
        self.bot = bot
        self.store = store

    async def notify_deleted(
        self,
        *,
        owner_telegram_id: int,
        lang: str,
        tz: str,
        prefs: Prefs,
        chat_title: str,
        rows: list[StoredMessage],
    ) -> int:
        sent = 0
        for row in sorted(rows, key=lambda r: (r.timestamp, r.message_id)):
            if row.is_outgoing and not prefs.get("antidelete.own"):
                continue
            try:
                await self._send_one(owner_telegram_id, lang, tz, chat_title, row)
                sent += 1
            except (TelegramBadRequest, TelegramForbiddenError, FloodWaitTooLong) as exc:
                logger.info("antidelete notice to %s failed: %s", owner_telegram_id, exc)
        return sent

    async def _send_one(self, owner: int, lang: str, tz: str, chat_title: str, row: StoredMessage) -> None:
        when = fmt_datetime(row.timestamp, tz)
        media: MediaFile | None = row.media[0] if row.media else None
        if media is None:
            text = row.text or t(lang, "antidelete.no_text")
            await notify_user(
                self.bot,
                owner,
                t(
                    lang,
                    "antidelete.notice",
                    chat=h(chat_title),
                    author=author_label(row),
                    time=when,
                    text=h(truncate(text, NOTICE_TEXT_LIMIT)),
                ),
            )
            return

        header = t(
            lang, "antidelete.notice_media", chat=h(chat_title), author=author_label(row), time=when, type=media.media_type
        )
        await notify_user(self.bot, owner, header)
        caption = truncate(row.text, TELEGRAM_CAPTION_LIMIT) if row.text else None
        source: InputFile | str | None = None
        if media.status == "saved" and media.file_path:
            path = self.store.absolute(media.file_path)
            if path is not None and path.is_file():
                source = FSInputFile(path, filename=media.file_name or path.name)
        if source is None:
            source = media.file_id  # Telegram may still have the file
        try:
            await self._send_media(owner, media.media_type, source, caption)
        except (TelegramBadRequest, TelegramForbiddenError, FloodWaitTooLong) as exc:
            reason = {
                "too_large": t(lang, "media.too_large"),
                "pending": t(lang, "media.pending"),
            }.get(media.status, t(lang, "media.failed"))
            logger.info("antidelete media resend failed: %s", exc)
            await notify_user(self.bot, owner, t(lang, "antidelete.media_unavailable", type=media.media_type, reason=reason))
            if caption:
                await notify_user(self.bot, owner, "«" + h(caption) + "»")

    async def _send_media(self, chat_id: int, media_type: str, source: InputFile | str, caption: str | None) -> Message:
        cap: dict[str, Any] = {"caption": caption, "parse_mode": None}
        senders: dict[str, Callable[[], Awaitable[Message]]] = {
            "photo": lambda: self.bot.send_photo(chat_id=chat_id, photo=source, **cap),
            "video": lambda: self.bot.send_video(chat_id=chat_id, video=source, **cap),
            "animation": lambda: self.bot.send_animation(chat_id=chat_id, animation=source, **cap),
            "document": lambda: self.bot.send_document(chat_id=chat_id, document=source, **cap),
            "audio": lambda: self.bot.send_audio(chat_id=chat_id, audio=source, **cap),
            "voice": lambda: self.bot.send_voice(chat_id=chat_id, voice=source, **cap),
            "video_note": lambda: self.bot.send_video_note(chat_id=chat_id, video_note=source),
            "sticker": lambda: self.bot.send_sticker(chat_id=chat_id, sticker=source),
        }
        factory = senders.get(media_type) or senders["document"]
        return await call_with_retry(factory, max_flood_wait=30)

    async def notify_edited(
        self, *, owner_telegram_id: int, lang: str, chat_title: str, result: EditResult
    ) -> None:
        empty = t(lang, "antidelete.no_text")
        await notify_user(
            self.bot,
            owner_telegram_id,
            t(
                lang,
                "antidelete.edited",
                chat=h(chat_title),
                author=author_label(result.stored),
                old=h(truncate(result.old_text or empty, 1600)),
                new=h(truncate(result.new_text or empty, 1600)),
            ),
        )
