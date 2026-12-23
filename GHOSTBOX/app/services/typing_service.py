"""`.print`: keep the "typing…" status alive in one chat by re-sending the chat action."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramNetworkError, TelegramServerError

from app.config import Settings
from app.database.models import ActiveTask
from app.i18n import t
from app.integrations.telegram import SEND_ERRORS, ChatSender, explain
from app.services.audit import AuditLog
from app.services.notify import TaskTarget, notify_target
from app.services.task_manager import TaskHandle, TaskManager, TaskStopped
from app.utils.formatting import h
from app.utils.locks import KeyedLock

logger = logging.getLogger(__name__)

TASK_TYPE = "print"
REFRESH_SECONDS = 4.5  # Telegram shows a chat action for at most 5 seconds
MAX_FAILURES = 5  # network errors in a row


class TypingService:
    def __init__(self, bot: Bot, tasks: TaskManager, config: Settings, audit: AuditLog) -> None:
        self.bot = bot
        self.tasks = tasks
        self.config = config
        self.audit = audit
        self.refresh_seconds = REFRESH_SECONDS
        self._starting = KeyedLock()

    async def start(self, target: TaskTarget, minutes: int) -> tuple[TaskHandle, bool]:
        """Start typing in `target`; an active .print elsewhere is replaced (one chat at a time)."""
        async with self._starting.of(target.user_id):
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
                except SEND_ERRORS as exc:
                    failures += 1
                    temporary = isinstance(exc, TelegramNetworkError | TelegramServerError)
                    if not temporary or failures >= MAX_FAILURES:
                        logger.warning("typing stopped: %s", exc)
                        raise TaskStopped("failed", explain(target.lang, exc)) from exc
                await asyncio.sleep(min(self.refresh_seconds, max(remaining, 0.1)))
        except TaskStopped as exc:
            await notify_target(self.bot, target, t(target.lang, "print.failed", reason=h(exc.reason)))
            raise
        await notify_target(self.bot, target, t(target.lang, "print.finished", chat=h(target.chat_title)))

    async def resume(self, row: ActiveTask) -> bool:
        try:
            TaskTarget.from_config(row.configuration)
            if datetime.fromisoformat(row.configuration["until"]) <= datetime.now(UTC):
                return False
        except (KeyError, ValueError, TypeError):
            return False
        await self.tasks.adopt(row, self._run)
        return True
