"""`.anim`: one message whose symbols move, because the bot edits it frame by frame."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.types import MessageEntity

from app.integrations.telegram import SEND_ERRORS, ChatSender, explain
from app.services.animations import frames
from app.services.audit import AuditLog
from app.services.notify import TaskTarget
from app.services.task_manager import TaskHandle, TaskManager, TaskStopped

logger = logging.getLogger(__name__)

TASK_TYPE = "anim"
FRAME_SECONDS = 0.8  # Telegram slows down whoever edits more often than about once a second


def _entities(text: str) -> list[MessageEntity]:
    return [MessageEntity(type="pre", offset=0, length=len(text))]  # only ASCII: 1 symbol = 1 unit


class AnimService:
    def __init__(self, bot: Bot, tasks: TaskManager, audit: AuditLog) -> None:
        self.bot = bot
        self.tasks = tasks
        self.audit = audit
        self.frame_seconds = FRAME_SECONDS

    async def start(self, target: TaskTarget, emoji: str) -> TaskHandle:
        handle = await self.tasks.start(
            user_id=target.user_id,
            chat_id=target.chat_id,
            task_type=TASK_TYPE,
            config={**target.to_config(), "picture": emoji},
            runner=self._run,
            business_connection_id=target.business_connection_id,
        )
        await self.audit.log(target.user_id, "anim.start", chat_id=target.chat_id, task_id=handle.task_id)
        return handle

    async def _run(self, handle: TaskHandle) -> None:
        target = TaskTarget.from_config(handle.config)
        sender = ChatSender(self.bot, target.chat_id, target.business_connection_id, max_flood_wait=10)
        first, *rest = frames(handle.config["picture"])
        loop = asyncio.get_running_loop()
        try:
            message = await sender.send_text(first, entities=_entities(first))
            next_at = loop.time()
            for text in rest:
                next_at = max(next_at + self.frame_seconds, loop.time())
                await asyncio.sleep(next_at - loop.time())
                await sender.edit_text(message.message_id, text, entities=_entities(text))
        except SEND_ERRORS as exc:  # the message was deleted or Telegram asks to wait: the picture stays as it is
            logger.info("animation stopped: %s", exc)
            raise TaskStopped("failed", explain(target.lang, exc)) from exc
