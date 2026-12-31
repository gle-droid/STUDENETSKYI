"""User data deletion and periodic retention clean-up."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete

from app.config import Settings
from app.database.database import Database
from app.database.models import ActionLog, AIUsage, User
from app.database.repositories import (
    PAYMENT_ACTIONS,
    AIUsageRepo,
    GroupMemberRepo,
    LogRepo,
    MessageRepo,
    ModerationRepo,
    SettingsRepo,
    TaskRepo,
    UserRepo,
)
from app.services.archive_service import ArchiveService
from app.services.audit import AuditLog
from app.services.business_service import BusinessService
from app.services.chat_modes import ChatModes
from app.services.context_cache import ContextCache
from app.services.feature_switch import FeatureSwitch
from app.services.message_store import MessageStore
from app.services.nodelete_service import NoDeleteService
from app.services.pro_service import ProService
from app.services.recap_service import RecapService
from app.services.settings_service import SettingsService
from app.services.task_manager import TaskManager
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

FINISHED_TASK_RETENTION = timedelta(days=7)
# Survive a wipe: without them "delete my data" + /start would give a new free trial every time, and paid days would be lost.
KEPT_AFTER_WIPE = ("pro.until", "pro.trial_used", "ref.rewarded", "ref.count", "ref.days", "code.used")


@dataclass
class PrivacyService:
    db: Database
    config: Settings
    users: UserService
    store: MessageStore
    tasks: TaskManager
    settings: SettingsService
    modes: ChatModes
    switch: FeatureSwitch
    business: BusinessService
    cache: ContextCache
    audit: AuditLog
    pro: ProService
    recap: RecapService
    nodelete: NoDeleteService

    async def clear_archive(self, user_id: int, chat_id: int | None = None) -> int:
        count = await self.store.clear_user(user_id, chat_id)
        await self.modes.erase_twin(user_id, chat_id)  # it keeps phrases of the owner
        await self.recap.erase(user_id, chat_id)
        self.nodelete.forget(user_id, chat_id)
        if chat_id is None:
            self.cache.clear_owner(user_id)
        else:
            self.cache.clear_chat(user_id, chat_id)
        await self.audit.log(user_id, "privacy.clear_archive", count=count, chat_id=chat_id or 0)
        return count

    async def wipe_user(self, user_id: int) -> None:
        """Delete everything about a user (cascades through foreign keys) except the Telegram id with the Pro and trial state."""
        async with self.pro.lock:  # days paid for or given at this very moment are added before or after, never lost in between
            await self._wipe(user_id)

    async def _wipe(self, user_id: int) -> None:
        await self.tasks.cancel_where(user_id, status="cancelled")
        await self.switch.modes_off(user_id)
        await self.store.clear_user(user_id)
        prefs = await self.settings.prefs(user_id)
        kept = {key: prefs.get(key) for key in KEPT_AFTER_WIPE if not prefs.is_default(key)}
        today = datetime.now(UTC).date()
        async with self.db.session() as s:
            # Payment records stay for the income total, without a name: the foreign key sets their user to NULL.
            await s.execute(delete(ActionLog).where(ActionLog.user_id == user_id, ActionLog.action.not_in(PAYMENT_ACTIONS)))
            user = await UserRepo(s).get(user_id)
            usage = await AIUsageRepo(s).get(user_id, today)  # or a wipe would give another day's worth of AI requests
            telegram_id = user.telegram_id if user else None
            await UserRepo(s).delete(user_id)
            s.expunge_all()
            if telegram_id is not None and (kept or usage):
                fresh = User(id=user_id, telegram_id=telegram_id)  # the same number: a payment being saved now still finds the person
                s.add(fresh)
                await s.flush()
                for key, value in {**kept, "promo.off": True}.items():  # and no news after "delete my data"
                    await SettingsRepo(s).set(fresh.id, key, value)
                if usage:
                    counted = {"requests": usage.requests, "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens}
                    s.add(AIUsage(user_id=fresh.id, day=today, **counted))
        await self.recap.erase(user_id)  # what was still in the memory
        self.users.forget(user_id)
        self.settings.forget(user_id)
        self.modes.forget_user(user_id)
        self.business.forget_user(user_id)
        self.cache.clear_owner(user_id)
        self.nodelete.forget(user_id)
        logger.info("user %s wiped their data", user_id)


@dataclass
class RetentionService:
    db: Database
    config: Settings
    store: MessageStore
    settings: SettingsService
    archive: ArchiveService
    recap: RecapService

    async def run(self) -> dict[str, int]:
        """Hourly job: remove what is too old or belongs to nobody, and ask again for the files Telegram did not give."""
        now = datetime.now(UTC)
        stats = {
            "messages": 0,
            "logs": 0,
            "tasks": 0,
            "mutes": 0,
            "members": 0,
            "ai_days": 0,
            "tmp": 0,
            "orphans": 0,
            "recap": 0,
            "media": 0,
        }
        chosen = await self.settings.of_everyone("storage.retention_days")
        async with self.db.session() as s:
            oldest = await MessageRepo(s).oldest_by_user()
        for user_id, first in oldest.items():
            before = now - timedelta(days=chosen.get(user_id, self.config.message_retention_days))
            if first >= before:
                continue
            try:
                stats["messages"] += await self.store.purge_expired(user_id, before)
            except Exception:
                logger.exception("retention failed for user %s", user_id)
        long_ago = now - timedelta(days=self.config.log_retention_days)
        async with self.db.session() as s:
            stats["logs"] = await LogRepo(s).purge_older_than(long_ago)
            stats["tasks"] = await TaskRepo(s).purge_finished(now - FINISHED_TASK_RETENTION)
            stats["mutes"] = await ModerationRepo(s).purge_finished(long_ago)
            stats["members"] = await GroupMemberRepo(s).purge_silent(long_ago)
            stats["ai_days"] = await AIUsageRepo(s).purge_older_than(long_ago.date())
        stats["recap"] = await self.recap.purge()
        stats["tmp"] = await self.archive.purge_tmp()
        stats["media"] = await self.store.drop_old_copies()
        stats["orphans"] = await self.store.delete_orphans()
        if any(stats.values()):
            logger.info("retention clean-up: %s", stats)
        await self.store.requeue_pending()
        return stats
