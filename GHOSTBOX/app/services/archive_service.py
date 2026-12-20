"""`.antichat`: build a ZIP archive of one stored chat.

The ZIP contains:
* `index.html` — a self-contained messenger-style page (dates, avatars, media, search);
* `media/` — saved media files that fit into the size budget;
* `metadata.json` — chat info, period, counts and the list of files left out.

Only messages GHOSTBOX stored after storage was enabled are included: the Bot API gives
bots no access to older history. The HTML is rendered with Jinja2 autoescaping and a strict
Content-Security-Policy (the only script is the inline search, allowed by a nonce).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import secrets
import shutil
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app import __version__
from app.config import Settings
from app.database.database import Database
from app.database.models import StoredMessage
from app.database.repositories import ChatRepo, MessageRepo
from app.services.message_store import MessageStore
from app.utils.formatting import to_local

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
MAX_MESSAGES = 50_000
MAX_AVATARS = 20
AVATAR_COLORS = ["#c0504d", "#4f81bd", "#9bbb59", "#8064a2", "#f79646", "#4bacc6", "#7f6084", "#d4a017"]
RESERVED_BYTES = 512 * 1024  # room for zip headers, HTML and metadata growth

LABELS = {
    "ru": {
        "archive": "архив GHOSTBOX",
        "messages": "Сообщений",
        "search": "Поиск по сообщениям",
        "photo": "фото",
        "deleted": "удалено",
        "edited": "изменено",
        "edits": "Прошлые версии",
        "nothing": "Ничего не найдено",
        "footer": "Архив создан GHOSTBOX. Содержит только сообщения, которые бот сохранил",
        "all_time": "всё время",
        "missing_skipped": "не поместилось в архив",
        "missing_too_large": "файл больше лимита загрузки",
        "missing_failed": "не удалось сохранить",
        "missing_pending": "ещё не скачано",
        "missing_disabled": "медиа не включены в архив",
        "missing_not_saved": "медиа не сохранялись",
        "months": ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"],
    },
    "en": {
        "archive": "GHOSTBOX archive",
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


def initials(name: str) -> str:
    letters = [part[0] for part in name.replace("@", " ").split() if part and part[0].isalnum()]
    return ("".join(letters[:2]) or "?").upper()


def color_for(key: str) -> str:
    digest = hashlib.sha256(key.encode()).digest()
    return AVATAR_COLORS[digest[0] % len(AVATAR_COLORS)]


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
        if not rows:
            raise ArchiveError("antichat.empty")
        chat_title = (chat.chat_title if chat else None) or str(request.chat_id)

        work_dir = self.config.tmp_dir / f"archive-{uuid.uuid4().hex}"
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            avatars = await self._avatars(rows, work_dir)
            result = await asyncio.to_thread(self._write_zip, request, chat_title, rows, avatars, work_dir)
        except BaseException:
            await asyncio.to_thread(shutil.rmtree, work_dir, True)
            raise
        return result

    async def _avatars(self, rows: list[StoredMessage], work_dir: Path) -> dict[int, Path]:
        """Download the first profile photo of each sender (best effort)."""
        result: dict[int, Path] = {}
        sender_ids = []
        for row in rows:
            if row.sender_id and row.sender_id not in sender_ids:
                sender_ids.append(row.sender_id)
        for sender_id in sender_ids[:MAX_AVATARS]:
            try:
                photos = await self.bot.get_user_profile_photos(user_id=sender_id, limit=1)
                if not photos.photos:
                    continue
                sizes = photos.photos[0]
                size = min(sizes, key=lambda p: abs((p.width or 0) - 160))
                file = await self.bot.get_file(size.file_id)
                if not file.file_path:
                    continue
                destination = work_dir / f"avatar_{int(sender_id)}.jpg"
                await self.bot.download_file(file.file_path, destination=destination, timeout=30)
                result[sender_id] = destination
            except (TelegramAPIError, OSError, TimeoutError) as exc:
                logger.debug("no avatar for %s: %s", sender_id, exc)
        return result

    # ------------------------------------------------------------------ zip (runs in a thread)
    def _write_zip(
        self,
        request: ArchiveRequest,
        chat_title: str,
        rows: list[StoredMessage],
        avatars: dict[int, Path],
        work_dir: Path,
    ) -> ArchiveResult:
        labels = LABELS.get(request.lang, LABELS["ru"])
        budget = self.config.upload_limit_bytes - RESERVED_BYTES
        zip_path = work_dir / f"ghostbox_chat_{request.chat_id}.zip"
        skipped: list[dict[str, Any]] = []
        media_count = 0
        used = 0
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            avatar_hrefs: dict[int, str] = {}
            for sender_id, path in avatars.items():
                size = path.stat().st_size
                if used + size > budget:
                    continue
                name = f"media/avatars/{int(sender_id)}.jpg"
                archive.write(path, name, compress_type=zipfile.ZIP_STORED)
                avatar_hrefs[sender_id] = name
                used += size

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
                        size = path.stat().st_size
                        if used + size > budget:
                            reason_key = "missing_skipped"
                        else:
                            name = f"media/{int(row.message_id)}_{path.name.split('_', 1)[-1]}"
                            archive.write(path, name, compress_type=zipfile.ZIP_STORED)
                            used += size
                            entry["href"] = name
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
                        skipped.append(
                            {
                                "message_id": row.message_id,
                                "type": media.media_type,
                                "file_name": media.file_name,
                                "size": media.file_size,
                                "reason": reason_key.removeprefix("missing_"),
                            }
                        )
                media_hrefs[row.id] = entry

            html = self._render_html(request, chat_title, rows, avatar_hrefs, media_hrefs, labels)
            archive.writestr("index.html", html)
            metadata = self._metadata(request, chat_title, rows, media_count, skipped)
            archive.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))

        size = zip_path.stat().st_size
        if size > self.config.upload_limit_bytes:
            with contextlib.suppress(OSError):
                zip_path.unlink()
            raise ArchiveError("antichat.too_large")
        return ArchiveResult(zip_path, chat_title, len(rows), media_count, skipped, size)

    def _render_html(
        self,
        request: ArchiveRequest,
        chat_title: str,
        rows: list[StoredMessage],
        avatar_hrefs: dict[int, str],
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
            sender = row.sender_name or (str(row.sender_id) if row.sender_id else "?")
            reply_text = texts_by_id.get(row.reply_to_message_id) if row.reply_to_message_id else None
            history = [h.get("text") or "" for h in (row.edit_history or []) if isinstance(h, dict)]
            items.append(
                {
                    "kind": "message",
                    "message": {
                        "id": row.message_id,
                        "day": day_key,
                        "outgoing": row.is_outgoing,
                        "sender": sender,
                        "initials": initials(sender),
                        "color": color_for(str(row.sender_id or sender)),
                        "avatar": avatar_hrefs.get(row.sender_id) if row.sender_id else None,
                        "text": row.text or "",
                        "search": " ".join(filter(None, [sender, row.text or ""])).lower(),
                        "time": local.strftime("%H:%M"),
                        "edited": row.edited_at is not None,
                        "deleted": row.deleted_at is not None,
                        "history": history,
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
            nonce=secrets.token_urlsafe(16),
            chat_title=chat_title,
            messages=rows,
            items=items,
            labels=labels,
            period=period,
            generated=to_local(datetime.now(UTC), request.tz).strftime("%d.%m.%Y %H:%M"),
        )

    @staticmethod
    def _day_label(local: datetime, labels: dict[str, Any]) -> str:
        month = labels["months"][local.month - 1]
        if labels is LABELS["en"]:
            return f"{month} {local.day}, {local.year}"
        return f"{local.day} {month} {local.year}"

    def _metadata(
        self,
        request: ArchiveRequest,
        chat_title: str,
        rows: list[StoredMessage],
        media_count: int,
        skipped: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            "generator": f"GHOSTBOX {__version__}",
            "generated_at": datetime.now(UTC).isoformat(),
            "chat": {"id": request.chat_id, "title": chat_title},
            "period": {
                "requested_from": request.since.isoformat() if request.since else None,
                "requested_to": request.until.isoformat() if request.until else None,
                "first_message": rows[0].timestamp.isoformat(),
                "last_message": rows[-1].timestamp.isoformat(),
            },
            "timezone": request.tz,
            "messages": len(rows),
            "deleted_messages": sum(1 for r in rows if r.deleted_at is not None),
            "edited_messages": sum(1 for r in rows if r.edited_at is not None),
            "media_included": media_count,
            "media_requested": request.include_media,
            "skipped_media": skipped,
            "note": "Only messages received by GHOSTBOX after message storage was enabled are included.",
        }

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
