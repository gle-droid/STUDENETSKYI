"""Keeps the server alive: a disk warning for the admins and a daily backup outside the server.

The backup holds what cannot be recovered otherwise: users, settings (with the Pro expiry),
connections, gift codes and payments. It never contains message texts, chat names or AI keys,
because it is sent to the admin's DM. Restore: `python -m app.restore_backup <file>`.
"""

from __future__ import annotations

import gzip
import json
import logging
import shutil
from datetime import UTC, datetime
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile
from sqlalchemy import DateTime, insert, select

from app.config import Settings
from app.database.database import Database
from app.database.models import ActionLog, Base, BusinessConnection, GiftCode, User, UserSetting, UTCDateTime
from app.database.repositories import PAYMENT_ACTIONS
from app.i18n import t
from app.integrations.telegram import notify_user

logger = logging.getLogger(__name__)

WARN_PERCENT = 80
STOP_MEDIA_PERCENT = 90  # the last 10% is kept for the database: a full disk would stop the whole bot
STOP_MESSAGES_PERCENT = 95  # the very last megabytes are for accounts and payments
REARM_PERCENT = 75
BACKUP_MODELS: tuple[type[Base], ...] = (User, UserSetting, BusinessConnection, GiftCode, ActionLog)  # parents first
BACKUP_FORMAT = 1


def disk_percent(config: Settings) -> float:
    usage = shutil.disk_usage(config.storage_dir if config.storage_dir.exists() else config.storage_dir.parent)
    available = usage.used + usage.free
    return usage.used * 100 / available if available else 0.0


async def export_data(db: Database) -> tuple[bytes, dict[str, int]]:
    tables: dict[str, list[dict[str, Any]]] = {}
    async with db.session() as s:
        for model in BACKUP_MODELS:
            query = select(model.__table__)
            if model is ActionLog:
                query = query.where(ActionLog.action.in_(PAYMENT_ACTIONS))
            rows = (await s.execute(query)).mappings()
            tables[model.__tablename__] = [
                {key: value.isoformat() if isinstance(value, datetime) else value for key, value in row.items()} for row in rows
            ]
    payload = {"format": BACKUP_FORMAT, "created_at": datetime.now(UTC).isoformat(), "tables": tables}
    data = gzip.compress(json.dumps(payload, ensure_ascii=False).encode())
    return data, {name: len(rows) for name, rows in tables.items()}


async def import_data(db: Database, data: bytes) -> dict[str, int]:
    """Fill an empty database from a backup. Refuses a database that already has users."""
    payload = json.loads(gzip.decompress(data))
    if payload.get("format") != BACKUP_FORMAT:
        raise ValueError("unknown backup format")
    counts: dict[str, int] = {}
    async with db.session() as s:
        if await s.scalar(select(User.id).limit(1)) is not None:
            raise ValueError("the database already has users: restore only into an empty one")
        for model in BACKUP_MODELS:
            rows = payload["tables"].get(model.__tablename__, [])
            dates = {c.name for c in model.__table__.columns if isinstance(c.type, UTCDateTime | DateTime)}
            for row in rows:
                for key in dates & row.keys():
                    row[key] = datetime.fromisoformat(row[key]) if row[key] else None
            if rows:
                await s.execute(insert(model.__table__), rows)
            counts[model.__tablename__] = len(rows)
    return counts


class MaintenanceService:
    def __init__(self, bot: Bot, db: Database, config: Settings) -> None:
        self.bot = bot
        self.db = db
        self.config = config
        self._warned = False
        self._state_file = config.storage_dir / "backup_message.json"

    def disk_percent(self) -> float:
        return disk_percent(self.config)

    async def check_disk(self) -> bool:
        """Scheduler job. One warning when the disk passes 80%, again only after it was freed."""
        percent = self.disk_percent()
        if percent < REARM_PERCENT:
            self._warned = False
        if percent < WARN_PERCENT or self._warned:
            return False
        self._warned = True
        text = t(self.config.default_language, "admin.disk_warning", percent=round(percent), stop=STOP_MEDIA_PERCENT)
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
            try:
                message = await self.bot.send_document(
                    chat_id=admin_id,
                    document=BufferedInputFile(data, filename=f"ghostbox_backup_{now:%Y-%m-%d}.json.gz"),
                    caption=t(self.config.default_language, "admin.backup_caption", users=counts["users"]),
                    disable_notification=True,
                )
            except TelegramAPIError as exc:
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
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        self._state_file.write_text(json.dumps(sent))
        logger.info("backup: %s, %s bytes", counts, len(data))
        return sent != previous and bool(sent)

    def _load_state(self) -> dict[str, int]:
        try:
            return {str(k): int(v) for k, v in json.loads(self._state_file.read_text()).items()}
        except (OSError, ValueError, AttributeError):
            return {}
