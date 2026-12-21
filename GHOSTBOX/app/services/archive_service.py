"""`.antichat`: build one HTML file with the stored conversation of a chat.

Just the conversation, like in Telegram: bubbles by day, and photos, stickers, videos and
voice messages right inside it (embedded into the file, so it opens on a phone with no
extra folders). Media that do not fit into Telegram's upload limit are left out with a note.

Only messages GHOSTBOX stored after storage was enabled are included: the Bot API gives
bots no access to older history. The HTML is rendered with Jinja2 autoescaping and a strict
Content-Security-Policy (the only script is the inline search, allowed by a nonce).
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from aiogram import Bot
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import Settings
from app.database.database import Database
from app.database.models import StoredMessage
from app.database.repositories import ChatRepo, MessageRepo
from app.services.message_store import MessageStore
from app.utils.formatting import to_local

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
MAX_MESSAGES = 50_000
RESERVED_BYTES = 512 * 1024  # room for the page itself (text, markup)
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
        "archive": "архив GHOSTBOX",
        "saved_by": "Сохранено",
        "messages": "Сообщений",
        "search": "Поиск по сообщениям",
        "photo": "фото",
        "deleted": "удалено",
        "edited": "изменено",
        "edits": "Прошлые версии",
        "nothing": "Ничего не найдено",
        "footer": "Архив создан GHOSTBOX. Содержит только сообщения, которые бот сохранил",
        "all_time": "всё время",
        "missing_skipped": "не поместилось по размеру",
        "missing_too_large": "файл больше лимита загрузки",
        "missing_failed": "не удалось сохранить",
        "missing_pending": "ещё не скачано",
        "missing_disabled": "медиа не включены в архив",
        "missing_not_saved": "медиа не сохранялись",
        "months": ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"],
    },
    "en": {
        "archive": "GHOSTBOX archive",
        "saved_by": "Saved by",
        "messages": "Messages",
        "search": "Search messages",
        "photo": "photo",
        "deleted": "deleted",
        "edited": "edited",
        "edits": "Previous versions",
        "nothing": "Nothing found",
        "footer": "Archive created by GHOSTBOX. Contains only messages the bot stored",
        "all_time": "all time",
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
    only_ids: frozenset[int] | None = None  # database ids: build the file from these messages only
    title_suffix: str = ""


@dataclass
class ArchiveResult:
    path: Path
    chat_title: str
    messages: int
    media: int
    skipped: list[dict[str, Any]] = field(default_factory=list)
    size: int = 0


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


class ArchiveService:
    def __init__(self, db: Database, bot: Bot, store: MessageStore, config: Settings) -> None:
        self.db = db
        self.bot = bot
        self.store = store
        self.config = config
        self._semaphore = asyncio.Semaphore(max(1, config.archive_workers))
        self._busy: set[int] = set()
        self._env = Environment(
            loader=FileSystemLoader(str(TEMPLATES_DIR)),
            autoescape=select_autoescape(["html", "j2"], default=True),
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def is_busy(self, user_id: int) -> bool:
        return user_id in self._busy

    async def build(self, request: ArchiveRequest) -> ArchiveResult:
        if request.user_id in self._busy:
            raise ArchiveError("antichat.busy")
        self._busy.add(request.user_id)
        try:
            async with self._semaphore:
                return await self._build(request)
        finally:
            self._busy.discard(request.user_id)

    async def _build(self, request: ArchiveRequest) -> ArchiveResult:
        async with self.db.session() as s:
            chat = await ChatRepo(s).get(request.user_id, request.chat_id)
            rows = list(
                await MessageRepo(s).list_for_chat(
                    request.user_id, request.chat_id, since=request.since, until=request.until, limit=MAX_MESSAGES
                )
            )
        if request.only_ids is not None:
            rows = [row for row in rows if row.id in request.only_ids]
        if not rows:
            raise ArchiveError("antichat.empty")
        chat_title = ((chat.chat_title if chat else None) or str(request.chat_id)) + request.title_suffix

        work_dir = self.config.tmp_dir / f"archive-{uuid.uuid4().hex}"
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            result = await asyncio.to_thread(self._write_html, request, chat_title, rows, work_dir)
        except BaseException:
            await asyncio.to_thread(shutil.rmtree, work_dir, True)
            raise
        return result

    # ------------------------------------------------------------------ html (runs in a thread)
    def _data_uri(self, path: Path) -> str:
        mime = MIME_TYPES.get(path.suffix.lower(), "application/octet-stream")
        return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")

    def _write_html(self, request: ArchiveRequest, chat_title: str, rows: list[StoredMessage], work_dir: Path) -> ArchiveResult:
        labels = LABELS.get(request.lang, LABELS["ru"])
        budget = self.config.upload_limit_bytes - RESERVED_BYTES - sum(len((r.text or "").encode()) * 2 for r in rows)
        skipped: list[dict[str, Any]] = []
        media_count = 0
        used = 0
        media_hrefs: dict[int, dict[str, Any]] = {}
        for row in rows:
            if not row.media:
                continue
            media = row.media[0]
            entry: dict[str, Any] = {"kind": media.media_type, "name": media.file_name or media.media_type}
            reason_key = None
            if not request.include_media:
                reason_key = "missing_disabled"
            elif media.status == "saved" and media.file_path:
                path = self.store.absolute(media.file_path)
                if path is None or not path.is_file():
                    reason_key = "missing_failed"
                else:
                    encoded = (path.stat().st_size + 2) // 3 * 4  # base64 grows the file by a third
                    if used + encoded > budget:
                        reason_key = "missing_skipped"
                    else:
                        entry["href"] = self._data_uri(path)
                        entry["ext"] = path.suffix.lower()
                        used += encoded
                        media_count += 1
            else:
                reason_key = {
                    "too_large": "missing_too_large",
                    "pending": "missing_pending",
                    "skipped": "missing_not_saved",
                }.get(media.status, "missing_failed")
            if reason_key:
                entry["reason"] = labels[reason_key]
                if request.include_media:
                    skipped.append({"message_id": row.message_id, "type": media.media_type, "reason": reason_key.removeprefix("missing_")})
            media_hrefs[row.id] = entry

        html = self._render_html(request, chat_title, rows, media_hrefs, labels)
        html_path = work_dir / f"chat_{request.chat_id}.html"
        html_path.write_text(html, encoding="utf-8")
        size = html_path.stat().st_size
        if size > self.config.upload_limit_bytes:
            with contextlib.suppress(OSError):
                html_path.unlink()
            raise ArchiveError("antichat.too_large")
        return ArchiveResult(html_path, chat_title, len(rows), media_count, skipped, size)

    def _render_html(
        self,
        request: ArchiveRequest,
        chat_title: str,
        rows: list[StoredMessage],
        media_hrefs: dict[int, dict[str, Any]],
        labels: dict[str, Any],
    ) -> str:
        texts_by_id = {row.message_id: row.text for row in rows}
        items: list[dict[str, Any]] = []
        last_day = None
        for row in rows:
            local = to_local(row.timestamp, request.tz)
            day_key = local.strftime("%Y-%m-%d")
            if day_key != last_day:
                items.append({"kind": "day", "key": day_key, "label": self._day_label(local, labels)})
                last_day = day_key
            reply_text = texts_by_id.get(row.reply_to_message_id) if row.reply_to_message_id else None
            items.append(
                {
                    "kind": "message",
                    "message": {
                        "id": row.message_id,
                        "day": day_key,
                        "outgoing": row.is_outgoing,
                        "text": row.text or "",
                        "time": local.strftime("%H:%M"),
                        "edited": row.edited_at is not None,
                        "deleted": row.deleted_at is not None,
                        "reply": (reply_text or "")[:120] if row.reply_to_message_id else None,
                        "media": media_hrefs.get(row.id),
                    },
                }
            )
        first, last = to_local(rows[0].timestamp, request.tz), to_local(rows[-1].timestamp, request.tz)
        period = f"{first:%d.%m.%Y} — {last:%d.%m.%Y}"
        template = self._env.get_template("archive.html.j2")
        return template.render(
            lang=request.lang,
            chat_title=chat_title,
            messages=rows,
            items=items,
            labels=labels,
            period=period,
        )

    @staticmethod
    def _day_label(local: datetime, labels: dict[str, Any]) -> str:
        month = labels["months"][local.month - 1]
        if labels is LABELS["en"]:
            return f"{month} {local.day}, {local.year}"
        return f"{local.day} {month} {local.year}"

    async def cleanup(self, result: ArchiveResult) -> None:
        await asyncio.to_thread(shutil.rmtree, result.path.parent, True)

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
