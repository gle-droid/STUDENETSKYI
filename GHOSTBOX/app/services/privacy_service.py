"""User data deletion and periodic retention clean-up."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete

from app.config import Settings
from app.database.database import Database
from app.database.models import ActionLog, User
from app.database.repositories import PAYMENT_ACTIONS, LogRepo, MessageRepo, SettingsRepo, TaskRepo, UserRepo
from app.services.archive_service import ArchiveService
from app.services.audit import AuditLog
from app.services.business_service import BusinessService
from app.services.chat_modes import ChatModes
from app.services.context_cache import ContextCache
from app.services.message_store import MessageStore
from app.services.settings_service import SettingsService
from app.services.sokrat_service import SokratService
from app.services.task_manager import TaskManager

logger = logging.getLogger(__name__)

FINISHED_TASK_RETENTION = timedelta(days=7)
# Survive a wipe: without them "delete my data" + /start would give a new free trial every time, and paid days would be lost.
KEPT_AFTER_WIPE = ("pro.until", "pro.trial_used", "ref.rewarded", "ref.count", "ref.days")


@dataclass
class PrivacyService:
    db: Database
    config: Settings
    store: MessageStore
    tasks: TaskManager
    settings: SettingsService
    modes: ChatModes
    business: BusinessService
    sokrat: SokratService
    cache: ContextCache
    audit: AuditLog

    async def clear_archive(self, user_id: int, chat_id: int | None = None) -> int:
        count = await self.store.clear_user(user_id, chat_id)
        if chat_id is None:
            self.cache.clear_owner(user_id)
        else:
            self.cache.clear_chat(user_id, chat_id)
        await self.audit.log(user_id, "privacy.clear_archive", count=count, chat_id=chat_id or 0)
        return count

    async def wipe_user(self, user_id: int) -> None:
        """Delete everything about a user (cascades through foreign keys) except the Telegram id with the Pro and trial state."""
        await self.tasks.cancel_where(user_id, status="cancelled")
        for chat_id, feature in await self.modes.enabled_chats(user_id):
            if feature == "sokrat":
                await self.sokrat.disable(user_id, chat_id)
        await self.store.clear_user(user_id)
        prefs = await self.settings.prefs(user_id)
        kept = {key: prefs.get(key) for key in KEPT_AFTER_WIPE if not prefs.is_default(key)}
        async with self.db.session() as s:
            # Payment records stay for the income total, without a name: the foreign key sets their user to NULL.
            await s.execute(delete(ActionLog).where(ActionLog.user_id == user_id, ActionLog.action.not_in(PAYMENT_ACTIONS)))
            user = await UserRepo(s).get(user_id)
            telegram_id = user.telegram_id if user else None
            await UserRepo(s).delete(user_id)
            s.expunge_all()
            if telegram_id is not None and kept:
                fresh = User(telegram_id=telegram_id)
                s.add(fresh)
                await s.flush()
                for key, value in kept.items():
                    await SettingsRepo(s).set(fresh.id, key, value)
        self.settings.forget(user_id)
        self.modes.forget_user(user_id)
        self.business.forget()
        self.business.owner_ok_until.pop(user_id, None)
        self.cache.clear_owner(user_id)
        self.sokrat.reset_context(user_id)
        logger.info("user %s wiped their data", user_id)


@dataclass
class RetentionService:
    db: Database
    config: Settings
    store: MessageStore
    settings: SettingsService
    archive: ArchiveService

    async def run(self) -> dict[str, int]:
        """Hourly job: expire stored messages, old logs, finished tasks and temp files."""
        now = datetime.now(UTC)
        stats = {"messages": 0, "logs": 0, "tasks": 0, "tmp": 0}
        async with self.db.session() as s:
            user_ids = await MessageRepo(s).user_ids_with_messages()
        for user_id in user_ids:
            prefs = await self.settings.prefs(user_id)
            days = int(prefs.get("storage.retention_days"))
            try:
                stats["messages"] += await self.store.purge_expired(user_id, now - timedelta(days=days))
            except Exception:
                logger.exception("retention failed for user %s", user_id)
        async with self.db.session() as s:
            stats["logs"] = await LogRepo(s).purge_older_than(now - timedelta(days=self.config.log_retention_days))
            stats["tasks"] = await TaskRepo(s).purge_finished(now - FINISHED_TASK_RETENTION)
        stats["tmp"] = await self.archive.purge_tmp()
        if any(stats.values()):
            logger.info("retention clean-up: %s", stats)
        return stats
