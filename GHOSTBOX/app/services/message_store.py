"""Storage of business messages and their media (the base of .antidelete and .antichat).

Messages are stored only for users who enabled storage or anti-delete, and only from
chats they allowed. Media files are downloaded in the background by a small worker pool;
Telegram lets bots download files up to 20 MB (`getFile`), bigger files keep only their
`file_id`, which still allows re-sending them while Telegram keeps the file. A file that
could not be downloaded because Telegram was not available stays `pending` and is tried again.
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramEntityTooLarge, TelegramNetworkError, TelegramServerError
from aiogram.types import Message
from sqlalchemy import and_, or_, select, update

from app.config import Settings
from app.database.database import Database
from app.database.models import MediaFile, StoredMessage, User
from app.database.repositories import ID_CHUNK, MediaRepo, MessageRepo, StoredRef
from app.integrations.telegram import FloodWaitTooLong, download_file
from app.services.disk import STOP_MEDIA_PERCENT, STOP_MESSAGES_PERCENT, Disk
from app.utils.formatting import display_name
from app.utils.media import MediaInfo, extension_for, extract_media, message_text, message_type
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

MAX_EDIT_HISTORY = 20
OLD_COPIES = 500  # are removed at a time
VIDEOS = {"video", "video_note", "animation"}
ORPHAN_AGE = 3600.0  # seconds: a younger file may still be on its way into the database
GIVE_UP_AFTER = timedelta(days=1)  # a file that cannot be downloaded for so long is marked as failed
_SAFE_NAME = re.compile(r"[^A-Za-z0-9_-]")


@dataclass(frozen=True)
class EditResult:
    stored: StoredMessage
    old_text: str | None
    new_text: str | None


class MessageStore:
    def __init__(self, db: Database, bot: Bot, config: Settings, disk: Disk) -> None:
        self.db = db
        self.bot = bot
        self.config = config
        self._queue: asyncio.Queue[int] = asyncio.Queue()
        self._queued: set[int] = set()
        self._workers: list[asyncio.Task[None]] = []
        self._quota_lock = asyncio.Lock()
        self.disk = disk
        self._own_deletions: RecentDict[tuple[int, int, int], float] = RecentDict(100_000)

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

    def chat_media_dir(self, user_id: int, chat_id: int) -> Path:
        return self.user_media_dir(user_id) / str(int(chat_id))

    # ------------------------------------------------------------------ write
    async def store(
        self,
        *,
        user_id: int,
        connection_id: str | None,
        message: Message,
        is_outgoing: bool,
        with_media: bool,
    ) -> bool:
        """False: not saved, because there is no room on the disk or the message is saved already."""
        if self.disk.percent() >= STOP_MESSAGES_PERCENT:
            return False
        sender = message.from_user
        media = extract_media(message)
        media_id: int | None = None
        async with self.db.session() as s:
            row_id = await MessageRepo(s).add(
                user_id=user_id,
                chat_id=message.chat.id,
                message_id=message.message_id,
                business_connection_id=connection_id,
                sender_id=sender.id if sender else None,
                sender_name=display_name(sender.first_name, sender.last_name, sender.username) if sender else None,
                sender_username=sender.username if sender else None,
                is_outgoing=is_outgoing,
                by_bot=message.sender_business_bot is not None,
                text=message_text(message),
                message_type=message_type(message),
                reply_to_message_id=message.reply_to_message.message_id if message.reply_to_message else None,
                media_group_id=message.media_group_id,
                timestamp=message.date if message.date.tzinfo else message.date.replace(tzinfo=UTC),
                edit_history=[],
            )
            if row_id is None:
                return False
            if media is not None:
                too_big = media.file_size is not None and media.file_size > self.config.download_limit_bytes
                status = "too_large" if too_big else ("pending" if with_media else "skipped")
                media_row = MediaFile(
                    message_id=row_id,
                    media_type=media.media_type,
                    file_id=media.file_id,
                    file_unique_id=media.file_unique_id,
                    file_name=media.file_name and media.file_name[:256],  # the sender may call a file whatever they like
                    mime_type=media.mime_type and media.mime_type[:128],
                    file_size=media.file_size,
                    status=status,
                )
                s.add(media_row)
                await s.flush()
                if status == "pending":
                    media_id = media_row.id
        if media_id is not None:
            self.enqueue(media_id)
        return True

    def note_own_deletions(self, user_id: int, chat_id: int, message_ids: list[int]) -> None:
        """Remember that GHOSTBOX itself deleted these, so antidelete does not report them as the partner's doing."""
        now = time.time()
        for message_id in message_ids:
            self._own_deletions[(user_id, chat_id, message_id)] = now

    def take_own_deletion(self, user_id: int, chat_id: int, message_id: int) -> bool:
        """True once, if this deletion was ours."""
        return self._own_deletions.pop((user_id, chat_id, message_id), None) is not None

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
            history = list(row.edit_history)
            history.append({"text": old_text, "replaced_at": when.isoformat()})
            row.edit_history = history[-MAX_EDIT_HISTORY:]
            row.text = new_text
            row.edited_at = when
            await s.flush()
            return EditResult(row, old_text, new_text)

    async def mark_deleted(self, user_id: int, chat_id: int, message_ids: Sequence[int]) -> list[StoredRef]:
        """Mark messages as deleted. Returns those GHOSTBOX has, without texts: there may be thousands of them."""
        found: list[StoredRef] = []
        now = datetime.now(UTC)
        for start in range(0, len(message_ids), ID_CHUNK):
            async with self.db.session() as s:
                found += await MessageRepo(s).mark_deleted(user_id, chat_id, message_ids[start : start + ID_CHUNK], now)
        return found

    async def load(self, user_id: int, ids: Sequence[int]) -> list[StoredMessage]:
        """A few messages (at most ID_CHUNK) by their database ids, oldest first."""
        async with self.db.session() as s:
            return await MessageRepo(s).by_ids(user_id, ids)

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
        """Files left from before a restart, and those Telegram did not give the last time. After a day it is no use."""
        async with self.db.session() as s:
            await MediaRepo(s).give_up(datetime.now(UTC) - GIVE_UP_AFTER)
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
        size_now = media.file_size or 0
        heavy_video = media.media_type in VIDEOS and size_now > self.config.max_video_file_mb * 1024 * 1024
        if self.disk.percent() >= STOP_MEDIA_PERCENT or heavy_video or (quota is not None and size_now > quota):
            # No room: keep only the file_id, Telegram can usually still re-send the file by it.
            async with self.db.session() as s:
                await MediaRepo(s).set_status(media_id, "skipped")
            return "skipped"
        unique = media.file_unique_id or str(media.id)
        destination = self.chat_media_dir(owner, chat_id) / f"{int(message_id)}_{_SAFE_NAME.sub('', unique)[:64]}.{info_ext}"
        relative = str(destination.relative_to(self.config.storage_dir))
        status, size = await self._fetch(media_id, media.file_id, destination)
        async with self.db.session() as s:
            known = await MediaRepo(s).set_status(media_id, status, relative if status == "saved" else None, size)
        if not known or status != "saved":  # not known: the message was deleted while its file was on the way
            await self.delete_files([relative])
            return status if known else "missing"
        if quota is not None:
            await self.enforce_quota(owner, quota)
        return status

    async def _fetch(self, media_id: int, file_id: str, destination: Path) -> tuple[str, int | None]:
        """Download one file. Returns its new status and, if it is saved, its size."""
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            await download_file(self.bot, file_id, destination, max_size=self.config.download_limit_bytes)
            return "saved", (await asyncio.to_thread(destination.stat)).st_size
        except TelegramEntityTooLarge:
            return "too_large", None
        except (TelegramNetworkError, TelegramServerError, FloodWaitTooLong) as exc:
            logger.info("media %s is not downloaded yet: %s", media_id, exc)
            return "pending", None
        except TelegramAPIError as exc:
            logger.info("media %s not downloaded: %s", media_id, exc)
            return ("too_large" if "too big" in str(exc).lower() else "failed"), None
        except OSError as exc:
            logger.warning("media %s not saved: %s", media_id, exc)
            return "failed", None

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

    async def drop_old_copies(self) -> int:
        """Remove old videos and photos from the disk. Their messages stay, with the file_id."""
        now = datetime.now(UTC)
        ages = ((VIDEOS, self.config.video_retention_days), ({"photo"}, self.config.photo_retention_days))
        old = or_(*(and_(MediaFile.media_type.in_(types), StoredMessage.timestamp < now - timedelta(days=days)) for types, days in ages))
        dropped = 0
        while True:
            async with self.db.session() as s:
                query = select(MediaFile.id, MediaFile.file_path).join(StoredMessage, MediaFile.message_id == StoredMessage.id)
                rows = (await s.execute(query.where(MediaFile.status == "saved", old).limit(OLD_COPIES))).all()
                if rows:
                    ids = [row.id for row in rows]
                    await s.execute(update(MediaFile).where(MediaFile.id.in_(ids)).values(status="skipped", file_path=None))
            if not rows:
                return dropped
            await self.delete_files([row.file_path for row in rows if row.file_path])
            dropped += len(rows)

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
            count = await MessageRepo(s).delete_all(user_id, chat_id)
        folder = self.user_media_dir(user_id) if chat_id is None else self.chat_media_dir(user_id, chat_id)
        await asyncio.to_thread(shutil.rmtree, folder, True)
        return count

    async def purge_expired(self, user_id: int, before: datetime) -> int:
        async with self.db.session() as s:
            repo = MessageRepo(s)
            paths = await repo.media_paths_for_user(user_id, before=before)
            count = await repo.delete_older_than(user_id, before)
        await self.delete_files(paths)
        return count

    async def delete_orphans(self) -> int:
        """Delete files that belong to no stored message: the bot was killed, or the database replaced, before they were noted."""
        removed = 0
        for user_id, files in (await asyncio.to_thread(self._files_by_user)).items():
            async with self.db.session() as s:
                known = set(await MessageRepo(s).media_paths_for_user(user_id))
            removed += await self.delete_files([relative for relative in files if relative not in known])
        return removed

    def _files_by_user(self) -> dict[int, list[str]]:
        """Saved files (paths as in the database) except those written a moment ago."""
        newest = time.time() - ORPHAN_AGE
        found: dict[int, list[str]] = {}
        for path in self.config.media_dir.glob("*/*/*"):
            owner = path.parent.parent.name
            try:
                if owner.isdigit() and path.stat().st_mtime < newest:
                    found.setdefault(int(owner), []).append(str(path.relative_to(self.config.storage_dir)))
            except FileNotFoundError:
                continue  # deleted while we were looking
        return found
