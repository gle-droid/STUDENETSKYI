"""`.anim` and `.type`: one message that moves or writes itself, because the bot edits it frame by frame."""

from __future__ import annotations

import asyncio
import logging
import math
import re
from collections.abc import Sequence
from contextlib import suppress
from functools import partial

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import MessageEntity

from app.i18n import count, t
from app.integrations.telegram import SEND_ERRORS, ChatSender, FloodWaitTooLong, explain
from app.services import animations, animations_dots
from app.services.audit import AuditLog
from app.services.notify import TaskTarget, notify_target
from app.services.task_manager import TaskHandle, TaskManager, TaskStopped

logger = logging.getLogger(__name__)

TASK_TYPE = "anim"
TYPE_TASK = "type"
FRAME_SECONDS = {"dots": 0.3, "emoji": 0.4, "type": 0.08}
MAX_TYPED = 1000  # letters
LONG_TEXT = 200  # letters: from here on it is typed twice as fast
MAX_STEPS = 100  # of a typed text, about 8 seconds, half as many of a long one: a longer one is typed by several letters
LAST_WORD = 3.0  # seconds to finish the text when it is stopped
# What the eye takes for one letter: a flag, or a symbol with its accents, skin tone and the emoji joined to it.
TAIL = r"[\u0300-\u036f\u20e3\ufe0f\U0001f3fb-\U0001f3ff]*"
LETTER = re.compile(rf"[\U0001f1e6-\U0001f1ff]{{2}}|.{TAIL}(?:\u200d.{TAIL})*", re.S)
# So many at once go at full speed, more of them skip frames: the whole bot may make about 30 requests a second.
FULL_SPEED = {"dots": 5, "emoji": 5, "type": 1}
OWN_EDITS = 18  # Telegram takes 20 quick edits of a message sent by the bot and then none for five minutes
SLOW_EDIT = 1.5  # an edit that took longer means that Telegram asks to go slower: every second frame, half as often


def pictures_of(style: str, emoji: str) -> tuple[str, ...]:
    return (animations if style == "emoji" else animations_dots).frames(emoji)


def typed_out(text: str) -> tuple[str, ...]:
    """The text as it is being typed: longer and longer."""
    letters = LETTER.findall(text)
    step = math.ceil(len(letters) / (MAX_STEPS // 2 if len(letters) >= LONG_TEXT else MAX_STEPS))
    steps = ("".join(letters[:end]) for end in range(step, len(letters), step))
    return (*(shown for shown in steps if not shown[-1].isspace()), text)  # Telegram cuts a space at the end: nothing would change


class AnimService:
    def __init__(self, bot: Bot, tasks: TaskManager, audit: AuditLog) -> None:
        self.bot = bot
        self.tasks = tasks
        self.audit = audit
        self.frame_seconds = dict(FRAME_SECONDS)
        self.running = 0
        self.cut = False  # Telegram has stopped an animation: from then on all of them make fewer edits

    async def start(self, target: TaskTarget, emoji: str, style: str, command_id: int | None = None) -> TaskHandle:
        """`command_id`: the owner's message that turns into the picture."""
        handle = await self.tasks.start(
            user_id=target.user_id,
            chat_id=target.chat_id,
            task_type=TASK_TYPE,
            config={**target.to_config(), "picture": emoji, "style": style},
            runner=partial(self._run, command_id),
            business_connection_id=target.business_connection_id,
        )
        await self.audit.log(target.user_id, "anim.start", chat_id=target.chat_id, task_id=handle.task_id)
        return handle

    async def type_text(self, target: TaskTarget, text: str, command_id: int | None = None) -> TaskHandle:
        """`command_id`: the owner's message that turns into the text. The text is not written down with the task."""
        handle = await self.tasks.start(
            user_id=target.user_id,
            chat_id=target.chat_id,
            task_type=TYPE_TASK,
            config=target.to_config(),
            runner=partial(self._type, text, command_id),
            business_connection_id=target.business_connection_id,
        )
        await self.audit.log(target.user_id, "type.start", chat_id=target.chat_id, task_id=handle.task_id)
        return handle

    async def _run(self, command_id: int | None, handle: TaskHandle) -> None:
        style = handle.config["style"]
        pictures = await asyncio.to_thread(pictures_of, style, handle.config["picture"])
        # The dots need a font where all symbols are equally wide; every symbol is one unit long.
        entities = [MessageEntity(type="pre", offset=0, length=len(pictures[0]))] if style == "dots" else None
        await self._show(handle, pictures, style, entities, command_id=command_id)

    async def _type(self, text: str, command_id: int | None, handle: TaskHandle) -> None:
        await self._show(handle, typed_out(text), "type", None, whole=True, command_id=command_id)

    async def _begin(self, sender: ChatSender, first: str, entities: list[MessageEntity] | None, command_id: int | None) -> int:
        """Show the first picture. Returns the message that is going to change."""
        if command_id is not None:
            try:
                await sender.edit_text(command_id, first, entities=entities)
                return command_id
            except TelegramBadRequest as exc:
                if "not found" in str(exc).lower():
                    raise  # the owner has deleted the command
                logger.info("the command cannot be edited, a new message is sent: %s", exc)
                await sender.delete([command_id])
        return (await sender.send_text(first, entities=entities)).message_id

    async def _show(
        self,
        handle: TaskHandle,
        pictures: Sequence[str],
        style: str,
        entities: list[MessageEntity] | None,
        whole: bool = False,
        command_id: int | None = None,
    ) -> None:
        """Send the first picture and turn it into the next ones. `whole`: when it is stopped, the last one is shown at once."""
        target = TaskTarget.from_config(handle.config)
        sender = ChatSender(self.bot, target.chat_id, target.business_connection_id, max_flood_wait=60 if whole else 10)
        loop = asyncio.get_running_loop()
        message_id = command_id
        self.running += 1
        try:
            message_id = await self._begin(sender, pictures[0], entities, command_id)
            next_at, shown, slow = loop.time(), 0, 1
            if not whole and (self.cut or message_id != command_id):
                slow = math.ceil((len(pictures) - 1) / OWN_EDITS)
            while shown < len(pictures) - 1:
                step = max(slow, math.ceil(self.running / FULL_SPEED[style]))
                pause, now = self.frame_seconds[style], loop.time()
                late = now - next_at - pause * step
                if whole and pause and late > 0:
                    step += int(late / pause)  # Telegram answered late: catch up, so that the pace stays even
                next_at += pause * step
                if not whole:
                    next_at = max(next_at, now)
                await asyncio.sleep(max(next_at - loop.time(), 0))
                before, shown = shown, min(shown + step, len(pictures) - 1)  # the last picture is always shown: it stays in the chat
                if pictures[shown] == pictures[before]:
                    continue  # Telegram refuses an edit that changes nothing
                began = loop.time()
                await sender.edit_text(message_id, pictures[shown], entities=entities)
                if loop.time() - began > SLOW_EDIT:
                    slow = len(pictures) if whole else max(slow, 2)  # half a word must not hang there: the rest at once
        except SEND_ERRORS as exc:  # the message was deleted or Telegram asks to wait: the picture stays as it is
            logger.info("animation stopped: %s", exc)
            if isinstance(exc, FloodWaitTooLong):  # otherwise the picture just stands still, and nobody knows why
                self.cut = self.cut or not whole
                wait = count(target.lang, "minute", math.ceil(exc.retry_after / 60))
                await notify_target(self.bot, target, t(target.lang, "anim.cut", time=wait))
            raise TaskStopped("failed", explain(target.lang, exc)) from exc
        except asyncio.CancelledError:  # .stop, or the bot restarts: half a word must not stay in the chat
            if whole and message_id is not None:
                with suppress(*SEND_ERRORS, TimeoutError):
                    await asyncio.wait_for(sender.edit_text(message_id, pictures[-1], entities=entities), LAST_WORD)
            raise
        finally:
            self.running -= 1
