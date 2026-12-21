"""`.antidelete`: when a stored message is deleted (or edited), send its copy to the owner.

Telegram only tells the bot *which* message ids were deleted (`deleted_business_messages`),
never their content — so only messages GHOSTBOX stored before deletion can be restored.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import FSInputFile, InputFile, Message

from app.database.models import MediaFile, StoredMessage
from app.i18n import t
from app.integrations.telegram import FloodWaitTooLong, call_with_retry, notify_user
from app.services.message_store import EditResult, MessageStore
from app.services.settings_service import Prefs
from app.utils.formatting import TELEGRAM_CAPTION_LIMIT, fmt_datetime, h, truncate

if TYPE_CHECKING:
    from app.services.archive_service import ArchiveService
    from app.services.audit import AuditLog

logger = logging.getLogger(__name__)

NOTICE_TEXT_LIMIT = 3300


def author_label(row: StoredMessage) -> str:
    name = row.sender_name or (str(row.sender_id) if row.sender_id else "?")
    if row.sender_username:
        return f"{h(name)} (@{h(row.sender_username)})"
    return h(name)


BULK_THRESHOLD = 20  # more deleted at once than this: one summary and a file instead of a message each
BULK_WINDOW = 2.0  # seconds to collect a deletion Telegram sends in several parts


@dataclass
class _Batch:
    owner_telegram_id: int
    user_id: int
    chat_id: int
    lang: str
    tz: str
    prefs: Prefs
    chat_title: str
    rows: dict[int, StoredMessage] = field(default_factory=dict)
    deadline: float = 0.0
    task: asyncio.Task | None = None


class AntideleteService:
    def __init__(self, bot: Bot, store: MessageStore, archive: ArchiveService | None = None, audit: AuditLog | None = None) -> None:
        self.bot = bot
        self.store = store
        self.archive = archive
        self.audit = audit
        self.bulk_threshold = BULK_THRESHOLD
        self.bulk_window = BULK_WINDOW
        self._batches: dict[tuple[int, int], _Batch] = {}

    async def deleted(
        self,
        *,
        user_id: int,
        owner_telegram_id: int,
        chat_id: int,
        lang: str,
        tz: str,
        prefs: Prefs,
        chat_title: str,
        rows: list[StoredMessage],
    ) -> None:
        """Collect deletions of one chat for a moment, then report them (one by one, or as a file)."""
        key = (user_id, chat_id)
        batch = self._batches.get(key)
        if batch is None:
            batch = self._batches[key] = _Batch(owner_telegram_id, user_id, chat_id, lang, tz, prefs, chat_title)
        batch.rows.update({row.id: row for row in rows})
        batch.deadline = time.monotonic() + self.bulk_window
        if batch.task is None:
            batch.task = asyncio.create_task(self._flush_later(key))

    async def _flush_later(self, key: tuple[int, int]) -> None:
        while True:
            delay = self._batches[key].deadline - time.monotonic()
            if delay <= 0:
                break
            await asyncio.sleep(delay)
        batch = self._batches.pop(key)
        try:
            await self._report(batch)
        except Exception:  # never let a background report crash silently
            logger.exception("antidelete report failed")

    async def _report(self, batch: _Batch) -> None:
        rows = sorted(batch.rows.values(), key=lambda r: (r.timestamp, r.message_id))
        own = bool(batch.prefs.get("antidelete.own"))
        reportable = [r for r in rows if own or not r.is_outgoing]
        if not reportable:
            return
        if len(reportable) <= self.bulk_threshold or self.archive is None:
            sent = await self.notify_deleted(
                owner_telegram_id=batch.owner_telegram_id,
                lang=batch.lang,
                tz=batch.tz,
                prefs=batch.prefs,
                chat_title=batch.chat_title,
                rows=reportable,
            )
            mode = "single"
        else:
            sent = await self._send_bulk(batch, rows)
            mode = "bulk"
        if self.audit is not None:
            await self.audit.log(batch.user_id, "antidelete.notified", chat_id=batch.chat_id, found=len(rows), sent=sent, mode=mode)

    async def _send_bulk(self, batch: _Batch, rows: list[StoredMessage]) -> int:
        """Many messages deleted at once (e.g. the whole chat): one summary with a file of them."""
        from app.services.archive_service import ArchiveError, ArchiveRequest

        assert self.archive is not None
        lang = batch.lang
        summary = t(lang, "antidelete.bulk", chat=h(batch.chat_title), count=len(rows))
        request = ArchiveRequest(
            user_id=batch.user_id,
            owner_telegram_id=batch.owner_telegram_id,
            chat_id=batch.chat_id,
            since=None,
            until=None,
            include_media=True,
            lang=lang,
            tz=batch.tz,
            only_ids=frozenset(r.id for r in rows),
            title_suffix=t(lang, "antidelete.bulk_title_suffix"),
        )
        try:
            result = await self.archive.build(request)
        except ArchiveError as exc:
            await notify_user(self.bot, batch.owner_telegram_id, summary + "\n\n" + t(lang, exc.key))
            return 1
        try:
            await call_with_retry(
                lambda: self.bot.send_document(
                    batch.owner_telegram_id,
                    FSInputFile(result.path, filename=f"deleted_{batch.chat_id}.html"),
                    caption=summary,
                ),
                max_flood_wait=60,
            )
            return 1
        except (TelegramBadRequest, TelegramForbiddenError, FloodWaitTooLong) as exc:
            logger.info("antidelete bulk file to %s failed: %s", batch.owner_telegram_id, exc)
            await notify_user(self.bot, batch.owner_telegram_id, summary)
            return 1
        finally:
            await self.archive.cleanup(result)

    async def shutdown(self) -> None:
        for batch in list(self._batches.values()):
            if batch.task is not None:
                batch.task.cancel()
        self._batches.clear()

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

        header = t(lang, "antidelete.notice_media", chat=h(chat_title), author=author_label(row), time=when, type=media.media_type)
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

    async def notify_edited(self, *, owner_telegram_id: int, lang: str, chat_title: str, result: EditResult) -> None:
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
