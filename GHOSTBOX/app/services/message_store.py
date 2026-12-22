"""Storage of business messages and their media (the base of .antidelete and .antichat).

Messages are stored only for users who enabled storage or anti-delete, and only from
chats they allowed. Media files are downloaded in the background by a small worker pool;
Telegram lets bots download files up to 20 MB (`getFile`), bigger files keep only their
`file_id`, which still allows re-sending them while Telegram keeps the file.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message
from sqlalchemy import select, update

from app.config import Settings
from app.database.database import Database
from app.database.models import MediaFile, StoredMessage, User
from app.database.repositories import MediaRepo, MessageRepo
from app.services.maintenance import STOP_MEDIA_PERCENT, STOP_MESSAGES_PERCENT, disk_percent
from app.utils.formatting import display_name
from app.utils.media import MediaInfo, extension_for, extract_media, message_text, message_type

logger = logging.getLogger(__name__)

MAX_EDIT_HISTORY = 20
_SAFE_NAME = re.compile(r"[^A-Za-z0-9_-]")


@dataclass(frozen=True)
class EditResult:
    stored: StoredMessage
    old_text: str | None
    new_text: str | None


class MessageStore:
    def __init__(self, db: Database, bot: Bot, config: Settings) -> None:
        self.db = db
        self.bot = bot
        self.config = config
        self._queue: asyncio.Queue[int] = asyncio.Queue()
        self._queued: set[int] = set()
        self._workers: list[asyncio.Task[None]] = []
        self._quota_lock = asyncio.Lock()
        self.disk_percent: Callable[[], float] = lambda: disk_percent(config)

    # ------------------------------------------------------------------ paths
    def absolute(self, relative: str) -> Path | None:
        """Resolve a stored relative path, refusing anything outside the media directory."""
        media_root = self.config.media_dir.resolve()
        path = (self.config.storage_dir / relative).resolve()
        if media_root not in path.parents:
            return None
        return path

    def user_media_dir(self, user_id: int) -> Path:
        return self.config.media_dir / str(int(user_id))

    # ------------------------------------------------------------------ write
    async def store(
        self,
        *,
        user_id: int,
        connection_id: str | None,
        message: Message,
        is_outgoing: bool,
        with_media: bool,
    ) -> StoredMessage | None:
        if self.disk_percent() >= STOP_MESSAGES_PERCENT:
            return None
        sender = message.from_user
        media = extract_media(message)
        row = StoredMessage(
            user_id=user_id,
            chat_id=message.chat.id,
            message_id=message.message_id,
            business_connection_id=connection_id,
            sender_id=sender.id if sender else None,
            sender_name=display_name(sender.first_name, sender.last_name, sender.username) if sender else None,
            sender_username=sender.username if sender else None,
            is_outgoing=is_outgoing,
            text=message_text(message),
            message_type=message_type(message),
            reply_to_message_id=message.reply_to_message.message_id if message.reply_to_message else None,
            media_group_id=message.media_group_id,
            timestamp=message.date if message.date.tzinfo else message.date.replace(tzinfo=UTC),
            edit_history=[],
        )
        media_id: int | None = None
        async with self.db.session() as s:
            added = await MessageRepo(s).add(row)
            if added is None:
                return None
            if media is not None:
                too_big = media.file_size is not None and media.file_size > self.config.download_limit_bytes
                status = "too_large" if too_big else ("pending" if with_media else "skipped")
                media_row = MediaFile(
                    message_id=added.id,
                    media_type=media.media_type,
                    file_id=media.file_id,
                    file_unique_id=media.file_unique_id,
                    file_name=media.file_name,
                    mime_type=media.mime_type,
                    file_size=media.file_size,
                    status=status,
                )
                s.add(media_row)
                await s.flush()
                if status == "pending":
                    media_id = media_row.id
        if media_id is not None:
            self.enqueue(media_id)
        return added

    async def record_edit(self, user_id: int, message: Message) -> EditResult | None:
        new_text = message_text(message)
        async with self.db.session() as s:
            row = await MessageRepo(s).get(user_id, message.chat.id, message.message_id)
            if row is None:
                return None
            old_text = row.text
            if old_text == new_text:
                return None
            edited_at = message.edit_date
            when = datetime.fromtimestamp(edited_at, UTC) if isinstance(edited_at, int) else (edited_at or datetime.now(UTC))
            history = list(row.edit_history or [])
            history.append({"text": old_text, "replaced_at": when.isoformat()})
            row.edit_history = history[-MAX_EDIT_HISTORY:]
            row.text = new_text
            row.edited_at = when
            await s.flush()
            return EditResult(row, old_text, new_text)

    async def mark_deleted(self, user_id: int, chat_id: int, message_ids: list[int]) -> list[StoredMessage]:
        found: list[StoredMessage] = []
        now = datetime.now(UTC)
        async with self.db.session() as s:
            repo = MessageRepo(s)
            for message_id in message_ids:
                row = await repo.get(user_id, chat_id, message_id)
                if row is None:
                    continue
                if row.deleted_at is None:
                    row.deleted_at = now
                found.append(row)
            await s.flush()
        return found

    # ------------------------------------------------------------------ media workers
    def enqueue(self, media_id: int) -> None:
        if media_id in self._queued:
            return
        self._queued.add(media_id)
        self._queue.put_nowait(media_id)

    def start_workers(self) -> None:
        if self._workers:
            return
        for index in range(max(1, self.config.media_download_workers)):
            self._workers.append(asyncio.create_task(self._worker(), name=f"media-worker-{index}"))

    async def requeue_pending(self) -> int:
        async with self.db.session() as s:
            rows = await MediaRepo(s).pending(limit=1000)
        for row in rows:
            self.enqueue(row.id)
        return len(rows)

    async def _worker(self) -> None:
        while True:
            media_id = await self._queue.get()
            try:
                await self.download(media_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("media download %s crashed", media_id)
            finally:
                self._queued.discard(media_id)
                self._queue.task_done()

    async def download(self, media_id: int) -> str:
        async with self.db.session() as s:
            found = (
                await s.execute(
                    select(MediaFile, StoredMessage)
                    .join(StoredMessage, MediaFile.message_id == StoredMessage.id)
                    .where(MediaFile.id == media_id)
                )
            ).first()
        if found is None:
            return "missing"
        media, message = found
        if media.status != "pending":
            return media.status
        owner, chat_id, message_id = message.user_id, message.chat_id, message.message_id
        info_ext = extension_for(
            MediaInfo(media.media_type, media.file_id, media.file_unique_id, media.file_size, media.mime_type, media.file_name)
        )
        quota = await self._quota_bytes(owner)
        if self.disk_percent() >= STOP_MEDIA_PERCENT or (quota is not None and (media.file_size or 0) > quota):
            # No room: keep only the file_id, Telegram can usually still re-send the file by it.
            async with self.db.session() as s:
                await MediaRepo(s).set_status(media_id, "skipped")
            return "skipped"
        file_id, unique = media.file_id, media.file_unique_id or str(media.id)
        relative = Path("media") / str(int(owner)) / str(int(chat_id)) / (f"{int(message_id)}_{_SAFE_NAME.sub('', unique)[:64]}.{info_ext}")
        destination = self.config.storage_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        status = "saved"
        try:
            file = await self.bot.get_file(file_id)
            if file.file_size and file.file_size > self.config.download_limit_bytes:
                status = "too_large"
            elif not file.file_path:
                status = "failed"
            else:
                await self.bot.download_file(file.file_path, destination=destination, timeout=120)
        except TelegramAPIError as exc:
            text = str(exc).lower()
            status = "too_large" if "too big" in text else "failed"
            logger.info("media %s not downloaded: %s", media_id, exc)
        except (OSError, TimeoutError) as exc:
            status = "failed"
            logger.warning("media %s download error: %s", media_id, exc)
        if status != "saved":
            with contextlib.suppress(OSError):
                destination.unlink(missing_ok=True)
        async with self.db.session() as s:
            await MediaRepo(s).set_status(media_id, status, str(relative) if status == "saved" else None)
            if status == "saved":
                size = destination.stat().st_size if destination.exists() else 0
                await s.execute(update(MediaFile).where(MediaFile.id == media_id).values(file_size=size))
        if status == "saved" and quota is not None:
            await self.enforce_quota(owner, quota)
        return status

    async def _quota_bytes(self, user_id: int) -> int | None:
        """The user's media limit, or None when unlimited (the bot's admins, or the quota is off)."""
        if not self.config.media_quota_mb:
            return None
        async with self.db.session() as s:
            telegram_id = await s.scalar(select(User.telegram_id).where(User.id == user_id))
        return None if telegram_id in self.config.admin_ids else self.config.media_quota_mb * 1024 * 1024

    async def enforce_quota(self, user_id: int, quota: int) -> int:
        """Remove the user's oldest saved files until the rest fits. The messages themselves stay."""
        async with self._quota_lock:
            async with self.db.session() as s:
                rows = (
                    await s.execute(
                        select(MediaFile.id, MediaFile.file_path, MediaFile.file_size)
                        .join(StoredMessage, MediaFile.message_id == StoredMessage.id)
                        .where(StoredMessage.user_id == user_id, MediaFile.status == "saved")
                        .order_by(StoredMessage.timestamp.desc(), MediaFile.id.desc())
                    )
                ).all()
                total, evicted = 0, []
                for row in rows:
                    total += row.file_size or 0
                    if total > quota:
                        evicted.append(row)
                if evicted:
                    ids = [row.id for row in evicted]
                    await s.execute(update(MediaFile).where(MediaFile.id.in_(ids)).values(status="skipped", file_path=None))
            await self.delete_files([row.file_path for row in evicted if row.file_path])
        return len(evicted)

    async def stop_workers(self) -> None:
        for worker in self._workers:
            worker.cancel()
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    # ------------------------------------------------------------------ delete
    async def delete_files(self, relative_paths: list[str]) -> int:
        removed = 0
        for relative in relative_paths:
            path = self.absolute(relative)
            if path is None:
                continue
            try:
                path.unlink(missing_ok=True)
                removed += 1
            except OSError:
                logger.warning("cannot delete media file %s", relative)
        return removed

    async def clear_user(self, user_id: int, chat_id: int | None = None) -> int:
        """Delete stored messages (and their files) of a user, optionally only one chat."""
        async with self.db.session() as s:
            repo = MessageRepo(s)
            if chat_id is None:
                count = await repo.delete_all(user_id)
            else:
                paths = await self._chat_media_paths(s, user_id, chat_id)
                count = await repo.delete_all(user_id, chat_id)
        if chat_id is None:
            await asyncio.to_thread(shutil.rmtree, self.user_media_dir(user_id), True)
        else:
            await self.delete_files(paths)
        return count

    async def _chat_media_paths(self, session, user_id: int, chat_id: int) -> list[str]:  # type: ignore[no-untyped-def]
        query = (
            select(MediaFile.file_path)
            .join(StoredMessage, MediaFile.message_id == StoredMessage.id)
            .where(StoredMessage.user_id == user_id, StoredMessage.chat_id == chat_id, MediaFile.file_path.is_not(None))
        )
        return [p for p in (await session.scalars(query)).all() if p]

    async def purge_expired(self, user_id: int, before: datetime) -> int:
        async with self.db.session() as s:
            repo = MessageRepo(s)
            paths = await repo.media_paths_for_user(user_id, before=before)
            count = await repo.delete_older_than(user_id, before)
        await self.delete_files(paths)
        return count
