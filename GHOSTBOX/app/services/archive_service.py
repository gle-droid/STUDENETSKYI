"""`.antichat`: the stored conversation of a chat as an HTML file.

Just the conversation, like in Telegram: bubbles by day, and photos, stickers, videos and
voice messages right inside it (embedded into the file, so it opens on a phone with no extra
folders). A long conversation becomes several files, each within Telegram's upload limit.

The file is written piece by piece: messages are read from the database in pages and media go
from disk to disk, so a huge archive needs no more memory than a small one.

Only messages GHOSTBOX stored after storage was enabled are included: the Bot API gives
bots no access to older history. The HTML is rendered with Jinja2 autoescaping and a strict
Content-Security-Policy: no scripts and no requests to the network.
"""

from __future__ import annotations

import asyncio
import base64
import errno
import logging
import os
import shutil
import uuid
from collections import deque
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO

from aiogram import Bot
from jinja2 import Environment, FileSystemLoader, Template, select_autoescape

from app.config import Settings
from app.database.database import Database
from app.database.models import MediaFile, StoredMessage
from app.database.repositories import ChatRepo, MessageRepo
from app.i18n import t
from app.services.message_store import MessageStore
from app.utils.formatting import h, to_local
from app.utils.locks import KeyedLock

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
PAGE = 500  # messages read from the database at once
MAX_PART_MESSAGES = 20_000  # a phone opens a longer page too slowly
MIN_FREE_BYTES = 20 * 1024 * 1024  # an archive never takes the last megabytes of the disk: the database needs them
READ_BYTES = 3 * 64 * 1024  # a multiple of 3: pieces of base64 then join without padding
PERIOD_BYTES = 160  # room in the page's title for the dates, known only when the file is finished
REPLY_CHARS = 120
MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
}

LABELS = {
    "ru": {
        "saved_by": "Сохранено",
        "part": "часть",
        "photo": "фото",
        "deleted": "удалено",
        "edited": "изменено",
        "missing_skipped": "не поместилось по размеру",
        "missing_too_large": "файл больше лимита загрузки",
        "missing_failed": "не удалось сохранить",
        "missing_pending": "ещё не скачано",
        "missing_disabled": "медиа не включены в архив",
        "missing_not_saved": "медиа не сохранялись",
        "months": ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"],
    },
    "en": {
        "saved_by": "Saved by",
        "part": "part",
        "photo": "photo",
        "deleted": "deleted",
        "edited": "edited",
        "missing_skipped": "did not fit into the archive",
        "missing_too_large": "file exceeds the download limit",
        "missing_failed": "could not be saved",
        "missing_pending": "not downloaded yet",
        "missing_disabled": "media excluded from the archive",
        "missing_not_saved": "media was not stored",
        "months": [
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ],
    },
}


class ArchiveError(Exception):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


@dataclass(frozen=True)
class ArchiveRequest:
    user_id: int
    owner_telegram_id: int
    chat_id: int
    since: datetime | None
    until: datetime | None
    include_media: bool
    lang: str
    tz: str
    only_ids: tuple[int, ...] | None = None  # database ids, oldest first: only these messages
    title_suffix: str = ""


@dataclass(frozen=True)
class ArchivePart:
    """One file of an archive."""

    path: Path
    filename: str
    number: int  # 0 = the whole archive is this one file
    chat_title: str
    messages: int
    media: int
    missing: int  # media that is only mentioned: it did not fit or was never saved
    size: int


def part_caption(lang: str, part: ArchivePart) -> str:
    key = "antichat.part" if part.number else "antichat.done"
    text = t(lang, key, chat=h(part.chat_title), number=part.number, messages=part.messages, media=part.media)
    return text + "\n" + t(lang, "antichat.skipped", count=part.missing) if part.missing else text


def period_bounds(period: str, now: datetime | None = None) -> tuple[datetime | None, datetime | None]:
    now = now or datetime.now(UTC)
    if period == "all":
        return None, None
    days = {"1": 1, "7": 7, "30": 30}.get(period)
    if days is None:
        raise ValueError(f"unknown period {period}")
    return now - timedelta(days=days), None


def parse_custom_period(raw: str, tz: str) -> tuple[datetime, datetime]:
    """Parse `DD.MM.YYYY-DD.MM.YYYY` in the user's time zone (end date inclusive)."""
    from zoneinfo import ZoneInfo

    parts = [p.strip() for p in raw.replace("—", "-").replace("–", "-").split("-")]
    if len(parts) != 2:
        raise ValueError("expected two dates")
    zone = ZoneInfo(tz)
    start = datetime.strptime(parts[0], "%d.%m.%Y").replace(tzinfo=zone)
    end = datetime.strptime(parts[1], "%d.%m.%Y").replace(tzinfo=zone) + timedelta(days=1) - timedelta(microseconds=1)
    if end < start:
        raise ValueError("end before start")
    if (end - start).days > 3660:
        raise ValueError("period too long")
    return start.astimezone(UTC), end.astimezone(UTC)


class _Writer:
    """Writes the files of one archive, one after another. Works in a thread."""

    def __init__(self, request: ArchiveRequest, title: str, folder: Path, limit: int, store: MessageStore, templates: Environment) -> None:
        self.request = request
        self.title = title
        self.folder = folder
        self.limit = limit
        self.store = store
        self.labels: dict[str, Any] = LABELS.get(request.lang, LABELS["ru"])
        self._message: Template = templates.get_template("archive_message.html.j2")
        # Places to fill in later. Random, so no text of a chat can be taken for one of them.
        period, body, self._media_mark = (f"@{uuid.uuid4().hex}@" for _ in range(3))
        page = templates.get_template("archive.html.j2").render(
            lang=request.lang, chat_title=title, labels=self.labels, period=period, messages=body
        )
        top, bottom = page.split(body)
        self._before_period, after_period = (piece.encode() for piece in top.split(period))
        self._top = self._before_period + b" " * PERIOD_BYTES + after_period
        self._bottom = bottom.encode()
        self._number = 0
        self._file: BinaryIO | None = None
        self._reset()

    def _reset(self) -> None:
        self._size = len(self._top) + len(self._bottom)
        self._messages = self._media = self._missing = 0
        self._day: str | None = None
        self._first: datetime | None = None
        self._last: datetime | None = None

    def write(self, rows: deque[StoredMessage], replies: dict[int, str]) -> ArchivePart | None:
        """Take messages from `rows` until there are none left (None) or the file is full (that file)."""
        while rows:
            if not self._add(rows[0], replies):
                return self.finish(last=False)
            rows.popleft()
        return None

    def finish(self, last: bool = True) -> ArchivePart | None:
        """Complete the current file. None: nothing has been written into it."""
        if self._file is None or self._first is None or self._last is None:
            return None
        number = 0 if last and self._number == 1 else self._number
        period = f"{self._first:%d.%m.%Y} — {self._last:%d.%m.%Y}"
        if number:
            period += f" · {self.labels['part']} {number}"
        path = Path(self._file.name)
        with self._file as file:
            file.write(self._bottom)
            file.seek(len(self._before_period))
            file.write(period.encode()[:PERIOD_BYTES])
        self._file = None
        part = ArchivePart(
            path=path,
            filename=f"chat_{self.request.chat_id}{f'_{number}' if number else ''}.html",
            number=number,
            chat_title=self.title,
            messages=self._messages,
            media=self._media,
            missing=self._missing,
            size=path.stat().st_size,
        )
        self._reset()
        return part

    @property
    def empty(self) -> bool:
        return not self._number

    def close(self) -> None:
        if self._file is not None:
            self._file.close()

    def _add(self, row: StoredMessage, replies: dict[int, str]) -> bool:
        """Write one message. False: there is no room for it in this file."""
        local = to_local(row.timestamp, self.request.tz)
        day = local.strftime("%Y-%m-%d")
        media, source, encoded = self._open(row.media[0]) if row.media else (None, None, 0)
        try:
            html = self._message.render(
                labels=self.labels,
                day=self._day_label(local) if day != self._day else None,
                m={
                    "outgoing": row.is_outgoing,
                    "deleted": row.deleted_at is not None,
                    "edited": row.edited_at is not None,
                    "reply": replies.get(row.reply_to_message_id) if row.reply_to_message_id else None,
                    "media": media,
                    "text": row.text or "",
                    "time": local.strftime("%H:%M"),
                },
            ).encode()
            if self._messages and (self._size + len(html) + encoded > self.limit or self._messages >= MAX_PART_MESSAGES):
                return False
            file = self._open_part() if self._file is None else self._file
            if source is None:
                file.write(html)
            else:
                before, after = html.split(self._media_mark.encode())
                file.write(before)
                while piece := source.read(READ_BYTES):
                    file.write(base64.b64encode(piece))
                file.write(after)
        finally:
            if source is not None:
                source.close()
        self._size += len(html) + encoded
        self._messages += 1
        self._media += source is not None
        self._missing += media is not None and source is None and self.request.include_media
        self._day = day
        self._first, self._last = self._first or local, local
        return True

    def _open_part(self) -> BinaryIO:
        self._check_space(0)
        self._number += 1
        self._file = open(self.folder / f"{self._number}.html", "wb")
        self._file.write(self._top)
        return self._file

    def _check_space(self, needed: int) -> None:
        if shutil.disk_usage(self.folder).free < MIN_FREE_BYTES + needed:
            raise ArchiveError("antichat.no_space")

    def _open(self, media: MediaFile) -> tuple[dict[str, Any], BinaryIO | None, int]:
        """What to show for the media, its opened file and that file's size inside the page."""
        entry: dict[str, Any] = {"kind": media.media_type, "name": media.file_name or media.media_type}
        if not self.request.include_media:
            return {**entry, "reason": self.labels["missing_disabled"]}, None, 0
        if media.status != "saved" or not media.file_path:
            reason = {"too_large": "too_large", "pending": "pending", "skipped": "not_saved"}.get(media.status, "failed")
            return {**entry, "reason": self.labels[f"missing_{reason}"]}, None, 0
        path = self.store.absolute(media.file_path)
        try:
            source = open(path, "rb") if path is not None and path.is_file() else None
        except OSError:
            source = None
        if source is None or path is None:
            return {**entry, "reason": self.labels["missing_failed"]}, None, 0
        encoded = (os.fstat(source.fileno()).st_size + 2) // 3 * 4  # base64 grows a file by a third
        if encoded > self.limit - len(self._top) - len(self._bottom) - 64 * 1024:
            source.close()
            return {**entry, "reason": self.labels["missing_skipped"]}, None, 0
        try:
            self._check_space(encoded)
        except ArchiveError:
            source.close()
            raise
        suffix = path.suffix.lower()
        mime = MIME_TYPES.get(suffix, "application/octet-stream")
        return {**entry, "href": f"data:{mime};base64,{self._media_mark}", "ext": suffix}, source, encoded

    def _day_label(self, local: datetime) -> str:
        month = self.labels["months"][local.month - 1]
        if self.labels is LABELS["en"]:
            return f"{month} {local.day}, {local.year}"
        return f"{local.day} {month} {local.year}"


class ArchiveService:
    def __init__(self, db: Database, bot: Bot, store: MessageStore, config: Settings) -> None:
        self.db = db
        self.bot = bot
        self.store = store
        self.config = config
        self._workers = asyncio.Semaphore(max(1, config.archive_workers))
        self._users = KeyedLock()
        self._templates = Environment(
            loader=FileSystemLoader(str(TEMPLATES_DIR)),
            autoescape=select_autoescape(["html", "j2"], default=True),
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def is_busy(self, user_id: int) -> bool:
        return self._users.busy(user_id)

    async def parts(self, request: ArchiveRequest, *, wait: bool = False) -> AsyncGenerator[ArchivePart, None]:
        """The files of the archive, one after another.

        A file is deleted when the next one is asked for, so send it before that. Use together with
        `contextlib.aclosing`: then nothing stays on the disk if the sending fails.
        `wait`: wait for this user's other archive instead of refusing.
        """
        if self.is_busy(request.user_id) and not wait:
            raise ArchiveError("antichat.busy")
        async with self._users.of(request.user_id), self._workers:
            folder = self.config.tmp_dir / f"archive-{uuid.uuid4().hex}"
            try:
                folder.mkdir(parents=True)
                async for part in self._build(request, folder):
                    yield part
                    await asyncio.to_thread(part.path.unlink, True)
            except OSError as exc:
                logger.exception("archive failed")
                raise ArchiveError("antichat.no_space" if exc.errno == errno.ENOSPC else "err.generic") from exc
            finally:
                await asyncio.to_thread(shutil.rmtree, folder, True)

    async def _build(self, request: ArchiveRequest, folder: Path) -> AsyncIterator[ArchivePart]:
        async with self.db.session() as s:
            chat = await ChatRepo(s).get(request.user_id, request.chat_id)
        title = ((chat.chat_title if chat else None) or str(request.chat_id)) + request.title_suffix
        writer = _Writer(request, title, folder, self.config.upload_limit_bytes, self.store, self._templates)
        try:
            async for page in self._pages(request):
                rows, replies = deque(page), await self._replies(request, page)
                while rows:
                    if (part := await asyncio.to_thread(writer.write, rows, replies)) is not None:
                        yield part
            if (part := await asyncio.to_thread(writer.finish)) is not None:
                yield part
        finally:
            writer.close()
        if writer.empty:
            raise ArchiveError("antichat.empty")

    async def _pages(self, request: ArchiveRequest) -> AsyncIterator[list[StoredMessage]]:
        """The messages of the archive, oldest first, a page at a time."""
        if request.only_ids is not None:
            for start in range(0, len(request.only_ids), PAGE):
                async with self.db.session() as s:
                    page = await MessageRepo(s).by_ids(request.user_id, request.only_ids[start : start + PAGE])
                yield page
            return
        after: StoredMessage | None = None
        while True:
            async with self.db.session() as s:
                page = await MessageRepo(s).page(
                    request.user_id, request.chat_id, since=request.since, until=request.until, after=after, limit=PAGE
                )
            if not page:
                return
            yield page
            after = page[-1]

    async def _replies(self, request: ArchiveRequest, page: list[StoredMessage]) -> dict[int, str]:
        """The beginnings of the messages which the messages of this page answer."""
        answered = {row.reply_to_message_id for row in page if row.reply_to_message_id}
        async with self.db.session() as s:
            return await MessageRepo(s).beginnings(request.user_id, request.chat_id, answered, REPLY_CHARS)

    async def purge_tmp(self, older_than: timedelta = timedelta(hours=1)) -> int:
        """Remove leftovers of crashed builds."""
        root = self.config.tmp_dir
        if not root.exists():
            return 0
        cutoff = datetime.now(UTC).timestamp() - older_than.total_seconds()
        removed = 0
        for entry in root.iterdir():
            try:
                if entry.stat().st_mtime < cutoff:
                    if entry.is_dir():
                        await asyncio.to_thread(shutil.rmtree, entry, True)
                    else:
                        entry.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                continue
        return removed
