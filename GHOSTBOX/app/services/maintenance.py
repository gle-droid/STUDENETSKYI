"""Keeps the server alive: a disk warning for the admins and a daily backup outside the server.

The backup holds what cannot be recovered otherwise: users, settings (with the Pro expiry),
connections, gift codes and payments. It never contains message texts, chat names or AI keys,
because it is sent to the admin's DM. Restore: `python -m app.restore_backup <file>`.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import os
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from functools import partial
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.methods import SendDocument
from aiogram.types import BufferedInputFile
from sqlalchemy import DateTime, insert, select

from app.config import Settings
from app.database.database import Database
from app.database.models import ActionLog, Base, BusinessConnection, GiftCode, PromoCode, User, UserSetting, UTCDateTime
from app.database.repositories import PAYMENT_ACTIONS
from app.i18n import t
from app.integrations.telegram import SEND_ERRORS, UPLOAD_TIMEOUT, call_with_retry, notify_user
from app.services.disk import REARM_PERCENT, STOP_MEDIA_PERCENT, STOP_MESSAGES_PERCENT, WARN_PERCENT, Disk

logger = logging.getLogger(__name__)

BACKUP_MODELS: tuple[type[Base], ...] = (User, UserSetting, BusinessConnection, GiftCode, PromoCode, ActionLog)  # parents first
BACKUP_FORMAT = 1


async def export_data(db: Database) -> tuple[bytes, dict[str, int]]:
    tables: dict[str, list[Mapping[str, Any]]] = {}
    async with db.session() as s:
        for model in BACKUP_MODELS:
            query = select(model.__table__)
            if model is ActionLog:
                query = query.where(ActionLog.action.in_(PAYMENT_ACTIONS))
            tables[model.__tablename__] = list((await s.execute(query)).mappings())
    data = await asyncio.to_thread(_pack, tables)  # seconds of work with many users: everybody else would wait
    return data, {name: len(rows) for name, rows in tables.items()}


def _pack(tables: Mapping[str, Iterable[Mapping[str, Any]]]) -> bytes:
    plain = {
        name: [{key: value.isoformat() if isinstance(value, datetime) else value for key, value in row.items()} for row in rows]
        for name, rows in tables.items()
    }
    payload = {"format": BACKUP_FORMAT, "created_at": datetime.now(UTC).isoformat(), "tables": plain}
    return gzip.compress(json.dumps(payload, ensure_ascii=False).encode())


async def import_data(db: Database, data: bytes) -> dict[str, int]:
    """Fill an empty database from a backup. Refuses a database that already has users."""
    try:
        payload = json.loads(gzip.decompress(data))
    except (OSError, EOFError, ValueError) as exc:
        raise ValueError("this file is not a GHOSTBOX backup or it is damaged") from exc
    if not isinstance(payload, dict) or payload.get("format") != BACKUP_FORMAT:
        raise ValueError("unknown backup format")
    known_users = {row["id"] for row in payload["tables"].get(User.__tablename__, [])}
    counts: dict[str, int] = {}
    async with db.session() as s:
        if await s.scalar(select(User.id).limit(1)) is not None:
            raise ValueError("the database already has users: restore only into an empty one")
        for model in BACKUP_MODELS:
            rows = _with_known_users(model, payload["tables"].get(model.__tablename__, []), known_users)
            dates = {c.name for c in model.__table__.columns if isinstance(c.type, UTCDateTime | DateTime)}
            for row in rows:
                for key in dates & row.keys():
                    row[key] = datetime.fromisoformat(row[key]) if row[key] else None
            if rows:
                await s.execute(insert(model.__table__), rows)
            counts[model.__tablename__] = len(rows)
    return counts


def _with_known_users(model: type[Base], rows: list[dict[str, Any]], known: set[int]) -> list[dict[str, Any]]:
    """The tables of a backup are read one after another: a user who came or left meanwhile must not spoil the restore."""
    links = [column for column in model.__table__.columns if column.foreign_keys]
    kept = []
    for row in rows:
        lost = [column for column in links if row.get(column.name) is not None and row[column.name] not in known]
        if all(column.nullable for column in lost):
            kept.append({**row, **{column.name: None for column in lost}})
    return kept


class MaintenanceService:
    def __init__(self, bot: Bot, db: Database, config: Settings, disk: Disk) -> None:
        self.bot = bot
        self.db = db
        self.config = config
        self.disk = disk
        self._warned: str | None = None
        self._state_file = config.storage_dir / "backup_message.json"

    async def check_disk(self) -> bool:
        """Scheduler job. One warning when the disk gets full and one when messages are not saved any more.

        The same warning comes again only after the disk was freed.
        """
        await self.disk.refresh()
        percent = self.disk.percent()
        if percent < REARM_PERCENT:
            self._warned = None
        if percent < WARN_PERCENT:
            return False
        warning = "admin.disk_full" if percent >= STOP_MESSAGES_PERCENT else "admin.disk_warning"
        if self._warned in {warning, "admin.disk_full"}:
            return False
        self._warned = warning
        text = t(self.config.default_language, warning, percent=round(percent), media=STOP_MEDIA_PERCENT, messages=STOP_MESSAGES_PERCENT)
        for admin_id in self.config.admin_ids:
            await notify_user(self.bot, admin_id, text)
        return True

    async def backup(self) -> bool:
        """Send a fresh backup to every admin silently and delete the previous one, so only one stays in the chat."""
        data, counts = await export_data(self.db)
        now = datetime.now(UTC)
        previous = self._load_state()
        sent: dict[str, int] = {}
        for admin_id in self.config.admin_ids:
            key = str(admin_id)
            document = SendDocument(
                chat_id=admin_id,
                document=BufferedInputFile(data, filename=f"ghostbox_backup_{now:%Y-%m-%d}.json.gz"),
                caption=t(self.config.default_language, "admin.backup_caption", users=counts["users"]),
                disable_notification=True,
            )
            try:
                message = await call_with_retry(partial(self.bot, document, request_timeout=UPLOAD_TIMEOUT))
            except SEND_ERRORS as exc:
                logger.warning("backup was not delivered: %s", exc)
                if key in previous:
                    sent[key] = previous[key]
                continue
            sent[key] = message.message_id
            if key in previous:
                try:
                    await self.bot.delete_message(chat_id=admin_id, message_id=previous[key])
                except TelegramAPIError as exc:  # deleted by hand or older than 48 hours
                    logger.info("old backup message not deleted: %s", exc)
        self._save_state(sent)
        logger.info("backup: %s, %s bytes", counts, len(data))
        return sent != previous and bool(sent)

    def _save_state(self, sent: dict[str, int]) -> None:
        """Written next to the old file and put in its place at once: a stop in the middle cannot leave half of it."""
        fresh = self._state_file.with_suffix(".tmp")
        try:
            fresh.parent.mkdir(parents=True, exist_ok=True)
            fresh.write_text(json.dumps(sent))
            os.replace(fresh, self._state_file)
        except OSError as exc:  # no room on the disk: the backup itself has been sent
            logger.warning("the place of the last backup is not saved: %s", exc)

    def _load_state(self) -> dict[str, int]:
        try:
            return {str(k): int(v) for k, v in json.loads(self._state_file.read_text()).items()}
        except (OSError, ValueError, TypeError, AttributeError):  # no backup yet, or the file is damaged
            return {}
