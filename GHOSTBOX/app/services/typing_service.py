"""`.print`: keep the "typing…" status alive in one chat by re-sending the chat action."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramServerError

from app.config import Settings
from app.database.models import ActiveTask
from app.i18n import t
from app.integrations.telegram import ChatSender, FloodWaitTooLong
from app.services.audit import AuditLog
from app.services.notify import TaskTarget, notify_target
from app.services.task_manager import TaskHandle, TaskManager, TaskStopped
from app.utils.formatting import h

logger = logging.getLogger(__name__)

TASK_TYPE = "print"
REFRESH_SECONDS = 4.5  # Telegram shows a chat action for at most 5 seconds


class TypingService:
    def __init__(self, bot: Bot, tasks: TaskManager, config: Settings, audit: AuditLog) -> None:
        self.bot = bot
        self.tasks = tasks
        self.config = config
        self.audit = audit
        self.refresh_seconds = REFRESH_SECONDS

    async def start(self, target: TaskTarget, minutes: int) -> tuple[TaskHandle, bool]:
        """Start typing in `target`; an active .print elsewhere is replaced (one chat at a time)."""
        replaced = await self.tasks.cancel_where(target.user_id, task_type=TASK_TYPE, status="replaced")
        until = datetime.now(UTC) + timedelta(minutes=minutes)
        handle = await self.tasks.start(
            user_id=target.user_id,
            chat_id=target.chat_id,
            task_type=TASK_TYPE,
            config={**target.to_config(), "until": until.isoformat(), "minutes": minutes},
            runner=self._run,
            business_connection_id=target.business_connection_id,
        )
        await self.audit.log(target.user_id, "print.start", chat_id=target.chat_id, minutes=minutes)
        return handle, bool(replaced)

    async def stop(self, user_id: int) -> bool:
        handles = await self.tasks.cancel_where(user_id, task_type=TASK_TYPE)
        if handles:
            await self.audit.log(user_id, "print.stop")
        return bool(handles)

    async def _run(self, handle: TaskHandle) -> None:
        cfg = handle.config
        target = TaskTarget.from_config(cfg)
        until = datetime.fromisoformat(cfg["until"])
        sender = ChatSender(self.bot, target.chat_id, target.business_connection_id, max_flood_wait=30)
        failures = 0
        try:
            while True:
                remaining = (until - datetime.now(UTC)).total_seconds()
                if remaining <= 0:
                    break
                try:
                    await sender.send_action("typing")
                    failures = 0
                except FloodWaitTooLong as exc:
                    raise TaskStopped("failed", t(target.lang, "spam.flood_stop", seconds=exc.retry_after)) from exc
                except (TelegramForbiddenError, TelegramBadRequest) as exc:
                    raise TaskStopped("failed", str(exc)[:200]) from exc
                except (TelegramNetworkError, TelegramServerError):
                    failures += 1
                    if failures >= 5:
                        raise TaskStopped("failed", "network") from None
                await asyncio.sleep(min(self.refresh_seconds, max(remaining, 0.1)))
        except TaskStopped as exc:
            await notify_target(self.bot, target, t(target.lang, "print.failed", reason=h(exc.reason)))
            raise
        await notify_target(self.bot, target, t(target.lang, "print.finished", chat=h(target.chat_title)))

    async def resume(self, row: ActiveTask) -> bool:
        try:
            until = datetime.fromisoformat(row.configuration["until"])
            TaskTarget.from_config(row.configuration)
        except (KeyError, ValueError, TypeError):
            return False
        if until <= datetime.now(UTC):
            return False
        await self.tasks.adopt(row, self._run)
        return True
