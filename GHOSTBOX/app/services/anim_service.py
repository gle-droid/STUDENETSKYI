"""`.anim`: one message whose emoji move, because the bot edits it frame by frame."""

from __future__ import annotations

import asyncio
import logging
import math

from aiogram import Bot
from aiogram.types import MessageEntity

from app.integrations.telegram import SEND_ERRORS, ChatSender, explain
from app.services import animations, animations_dots
from app.services.audit import AuditLog
from app.services.notify import TaskTarget
from app.services.task_manager import TaskHandle, TaskManager, TaskStopped

logger = logging.getLogger(__name__)

TASK_TYPE = "anim"
FRAME_SECONDS = {"dots": 0.3, "emoji": 0.4}
FULL_SPEED = 5  # so many animations at once go at full speed: the whole bot may make about 30 requests a second
SLOW_EDIT = 1.5  # an edit that took longer means that Telegram asks to go slower: every second frame, half as often


def pictures_of(style: str, emoji: str) -> tuple[str, ...]:
    return (animations if style == "emoji" else animations_dots).frames(emoji)


class AnimService:
    def __init__(self, bot: Bot, tasks: TaskManager, audit: AuditLog) -> None:
        self.bot = bot
        self.tasks = tasks
        self.audit = audit
        self.frame_seconds = dict(FRAME_SECONDS)
        self.running = 0

    async def start(self, target: TaskTarget, emoji: str, style: str) -> TaskHandle:
        handle = await self.tasks.start(
            user_id=target.user_id,
            chat_id=target.chat_id,
            task_type=TASK_TYPE,
            config={**target.to_config(), "picture": emoji, "style": style},
            runner=self._run,
            business_connection_id=target.business_connection_id,
        )
        await self.audit.log(target.user_id, "anim.start", chat_id=target.chat_id, task_id=handle.task_id)
        return handle

    async def _run(self, handle: TaskHandle) -> None:
        self.running += 1
        try:
            await self._show(handle)
        finally:
            self.running -= 1

    async def _show(self, handle: TaskHandle) -> None:
        target, style = TaskTarget.from_config(handle.config), handle.config["style"]
        sender = ChatSender(self.bot, target.chat_id, target.business_connection_id, max_flood_wait=10)
        pictures = await asyncio.to_thread(pictures_of, style, handle.config["picture"])
        # The dots need a font where all symbols are equally wide; every symbol is one unit long.
        entities = [MessageEntity(type="pre", offset=0, length=len(pictures[0]))] if style == "dots" else None
        loop = asyncio.get_running_loop()
        try:
            message = await sender.send_text(pictures[0], entities=entities)
            next_at, shown, slow = loop.time(), 0, 1
            while shown < len(pictures) - 1:
                step = max(slow, math.ceil(self.running / FULL_SPEED))
                next_at = max(next_at + self.frame_seconds[style] * step, loop.time())
                await asyncio.sleep(next_at - loop.time())
                before, shown = shown, min(shown + step, len(pictures) - 1)  # the last picture is always shown: it stays in the chat
                if pictures[shown] == pictures[before]:
                    continue  # Telegram refuses an edit that changes nothing
                began = loop.time()
                await sender.edit_text(message.message_id, pictures[shown], entities=entities)
                if loop.time() - began > SLOW_EDIT:
                    slow = 2
        except SEND_ERRORS as exc:  # the message was deleted or Telegram asks to wait: the picture stays as it is
            logger.info("animation stopped: %s", exc)
            raise TaskStopped("failed", explain(target.lang, exc)) from exc
