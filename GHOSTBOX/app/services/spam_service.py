"""`.spam`: send a text N times, one message at a time at an even pace; stoppable at any time.

Telegram limits (FloodWait, blocks, bans) are respected: a long FloodWait or a refusal stops the task.
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from app.config import Settings
from app.database.models import ActiveTask
from app.i18n import t
from app.integrations.telegram import ChatSender, FloodWaitTooLong
from app.keyboards.common import stop_task_kb
from app.services.audit import AuditLog
from app.services.notify import TaskTarget, notify_target
from app.services.task_manager import TaskHandle, TaskManager, TaskStopped
from app.utils.formatting import h, truncate

logger = logging.getLogger(__name__)

TASK_TYPE = "spam"
GROUP_MIN_INTERVAL = 3.0  # Telegram allows ~20 messages per minute in a group
MAX_TEXT_LENGTH = 1000


class SpamService:
    def __init__(self, bot: Bot, tasks: TaskManager, config: Settings, audit: AuditLog) -> None:
        self.bot = bot
        self.tasks = tasks
        self.config = config
        self.audit = audit

    def effective_interval(self, kind: str, interval: float) -> float:
        interval = max(interval, self.config.spam_min_interval)
        if kind == "group":
            interval = max(interval, GROUP_MIN_INTERVAL)
        return round(interval, 2)

    async def start(self, target: TaskTarget, text: str, count: int, interval: float) -> TaskHandle:
        config = {
            **target.to_config(),
            "text": text,
            "count": count,
            "interval": self.effective_interval(target.kind, interval),
            "sent": 0,
        }
        handle = await self.tasks.start(
            user_id=target.user_id,
            chat_id=target.chat_id,
            task_type=TASK_TYPE,
            config=config,
            runner=self._run,
            business_connection_id=target.business_connection_id,
        )
        await self.audit.log(target.user_id, "spam.start", count=count, chat_id=target.chat_id, task_id=handle.task_id)
        return handle

    async def _run(self, handle: TaskHandle) -> None:
        cfg = handle.config
        target = TaskTarget.from_config(cfg)
        sender = ChatSender(self.bot, target.chat_id, target.business_connection_id, max_flood_wait=self.config.spam_max_flood_wait)
        try:
            loop = asyncio.get_running_loop()
            next_at = loop.time()
            while cfg["sent"] < cfg["count"]:
                try:
                    await sender.send_text(cfg["text"])
                except FloodWaitTooLong as exc:
                    raise TaskStopped("failed", t(target.lang, "spam.flood_stop", seconds=exc.retry_after)) from exc
                except (TelegramForbiddenError, TelegramBadRequest) as exc:
                    raise TaskStopped("failed", str(exc)[:200]) from exc
                cfg["sent"] += 1
                if cfg["sent"] % 20 == 0:
                    await self.tasks.save_progress(handle)
                if cfg["sent"] < cfg["count"]:
                    # The interval includes the sending time; after a slow send or a FloodWait nothing is caught up in a burst.
                    next_at = max(next_at + float(cfg["interval"]), loop.time())
                    await asyncio.sleep(next_at - loop.time())
        except TaskStopped as exc:
            await notify_target(
                self.bot,
                target,
                t(target.lang, "spam.failed", sent=cfg["sent"], count=cfg["count"], reason=h(exc.reason)),
            )
            await self.audit.log(target.user_id, "spam.finish", "failed", task_id=handle.task_id, sent=cfg["sent"])
            raise
        await self.audit.log(target.user_id, "spam.finish", task_id=handle.task_id, sent=cfg["sent"])

    async def stop(self, user_id: int, chat_id: int | None) -> list[TaskHandle]:
        handles = await self.tasks.cancel_where(user_id, chat_id, TASK_TYPE)
        for handle in handles:
            await self.audit.log(user_id, "spam.stop", task_id=handle.task_id, sent=handle.config.get("sent", 0))
        return handles

    def started_text(self, lang: str, handle: TaskHandle) -> str:
        cfg = handle.config
        return t(
            lang,
            "spam.started",
            count=cfg["count"],
            text=h(truncate(cfg["text"], 60)),
            interval=cfg["interval"],
        )

    def started_markup(self, lang: str, handle: TaskHandle):  # type: ignore[no-untyped-def]
        return stop_task_kb(lang, handle.task_id)

    async def resume(self, row: ActiveTask) -> bool:
        """Spam is never resumed automatically after a restart: the owner is told instead."""
        try:
            target = TaskTarget.from_config(row.configuration)
        except (KeyError, ValueError, TypeError):
            return False
        cfg = row.configuration
        await notify_target(
            self.bot,
            target,
            t(
                target.lang,
                "spam.interrupted",
                chat=h(target.chat_title),
                sent=cfg.get("sent", 0),
                count=cfg.get("count", 0),
            ),
        )
        return False
