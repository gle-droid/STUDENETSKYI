"""`.ghost`: read a chat without opening it, and messages of your own that vanish.

Ghost reading: every message from the other person is copied to the owner's DM with the bot.
The owner reads it there, so the chat itself stays unopened and Telegram shows no "read"
ticks. The «✍️ Ответить» button or a reply to the copy goes back into the chat on the owner's
behalf. The «👁 Прочитать» button marks the original as read (readBusinessMessage, needs the
"mark as read" right).

Vanish: the owner's own messages in the chat are deleted after a delay (1 min – 24 h) with
deleteBusinessMessages. Pending deletions are kept in the chat's mode settings, so they
survive a restart; a scheduler job deletes the due ones.

The copy's button carries the chat and message ids, so replies still route after a restart.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup, Message

from app.i18n import t
from app.integrations.telegram import SEND_ERRORS, TEMPORARY_ERRORS, ChatSender, call_with_retry, explain
from app.keyboards.callbacks import GhostCb
from app.keyboards.common import DANGER, PRIMARY, btn
from app.services.business_service import BusinessService, ConnectionInfo
from app.services.chat_modes import VANISH, ChatModes, Mode
from app.utils.formatting import h, truncate
from app.utils.media import extract_media

logger = logging.getLogger(__name__)

MIN_VANISH = 60
MAX_VANISH = 24 * 3600
MAX_PENDING = 500  # per chat; older pending deletions are dropped first
REPLY_TTL = 600  # seconds «✍️ Ответить» waits for the text, so a forgotten press never sends a stray message
CAPTIONLESS = {"video_note", "sticker"}


def ghost_markup(lang: str, chat_id: int, message_id: int, read: bool = False) -> InlineKeyboardMarkup:
    action, key = ("noop", "ghost.btn_read_done") if read else ("read", "ghost.btn_read")
    data = GhostCb(action=action, chat_id=chat_id, message_id=message_id).pack()
    answer = GhostCb(action="reply", chat_id=chat_id, message_id=message_id).pack()
    return InlineKeyboardMarkup(inline_keyboard=[[btn(t(lang, "ghost.btn_reply"), answer, PRIMARY), btn(t(lang, key), data)]])


def ghost_prompt_markup(lang: str, chat_id: int, message_id: int) -> InlineKeyboardMarkup:
    data = GhostCb(action="cancel", chat_id=chat_id, message_id=message_id).pack()
    return InlineKeyboardMarkup(inline_keyboard=[[btn(t(lang, "btn.cancel"), data, DANGER)]])


def ghost_origin(message: Message) -> GhostCb | None:
    """The business chat a DM copy came from, read from the copy's own button."""
    markup = message.reply_markup
    if markup is None or not markup.inline_keyboard:
        return None
    for row in markup.inline_keyboard:
        for button in row:
            data = button.callback_data or ""
            if data.startswith(GhostCb.__prefix__ + ":"):
                try:
                    return GhostCb.unpack(data)
                except (TypeError, ValueError):
                    return None
    return None


def pending_items(config: dict[str, Any]) -> list[list[Any]]:
    """Planned deletions [message_id, when, connection_id] from a saved configuration; damaged entries are skipped."""
    items = config.get("pending")
    if not isinstance(items, list):
        return []
    return [i for i in items if isinstance(i, list) and [type(value) for value in i] == [int, int, str]]


class GhostService:
    def __init__(self, bot: Bot, modes: ChatModes, business: BusinessService) -> None:
        self.bot = bot
        self.modes = modes
        self.business = business

    # --- ghost reading

    async def copy_to_owner(self, owner_telegram_id: int, chat_title: str, message: Message, lang: str) -> bool:
        """Copy one partner message to the owner's DM. Returns False if there was nothing to copy."""
        markup = ghost_markup(lang, message.chat.id, message.message_id)
        header = t(lang, "ghost.copy_header", chat=h(chat_title))
        media = extract_media(message)
        dm = owner_telegram_id
        if media is None:
            text = message.text or message.caption
            if not text:
                body = t(lang, "ghost.copy_other")
            else:
                body = h(truncate(text, 4096 - len(header) - 1))  # cut before escaping: half an "&lt;" is rejected
            await call_with_retry(
                lambda: self.bot.send_message(chat_id=dm, text=f"{header}\n{body}", parse_mode="HTML", reply_markup=markup),
                max_flood_wait=30,
            )
            return True
        if media.media_type in CAPTIONLESS:
            await call_with_retry(lambda: self.bot.send_message(chat_id=dm, text=header, parse_mode="HTML"), max_flood_wait=30)
            # The media carries the buttons too, so a reply to it also finds its chat.
            await call_with_retry(
                lambda: (
                    self.bot.send_sticker(chat_id=dm, sticker=media.file_id, reply_markup=markup)
                    if media.media_type == "sticker"
                    else self.bot.send_video_note(chat_id=dm, video_note=media.file_id, reply_markup=markup)
                ),
                max_flood_wait=30,
            )
            return True
        caption = header if not message.caption else f"{header}\n{h(truncate(message.caption, 1024 - len(header) - 1))}"
        cap: dict[str, Any] = {"caption": caption, "parse_mode": "HTML", "reply_markup": markup}
        fid = media.file_id
        senders: dict[str, Callable[[], Awaitable[Message]]] = {
            "photo": lambda: self.bot.send_photo(chat_id=dm, photo=fid, **cap),
            "video": lambda: self.bot.send_video(chat_id=dm, video=fid, **cap),
            "animation": lambda: self.bot.send_animation(chat_id=dm, animation=fid, **cap),
            "audio": lambda: self.bot.send_audio(chat_id=dm, audio=fid, **cap),
            "voice": lambda: self.bot.send_voice(chat_id=dm, voice=fid, **cap),
        }
        factory = senders.get(media.media_type) or (lambda: self.bot.send_document(chat_id=dm, document=fid, **cap))
        try:
            await call_with_retry(factory, max_flood_wait=30)
        except TelegramBadRequest as exc:
            if "SelfDestructingPhoto" not in str(exc):
                raise
            # Use Telegram's documented server-side copy operation as a separate
            # supported path. Do not download, retype, or reconstruct protected media.
            try:
                await call_with_retry(
                    lambda: self.bot.copy_message(
                        chat_id=dm,
                        from_chat_id=message.chat.id,
                        message_id=message.message_id,
                    ),
                    max_flood_wait=30,
                )
            except TelegramAPIError:
                logger.info("Telegram copyMessage also rejected view-once media in chat %s", message.chat.id)
                raise exc
        return True

    async def reply_from_dm(self, user_id: int, origin: GhostCb, reply: Message, lang: str) -> tuple[bool, str]:
        """Send the owner's DM reply into the business chat: is it sent, and what to tell the owner."""
        info = await self.business.active_for_user(user_id)
        if info is None:
            return False, t(lang, "ghost.no_connection")
        if not info.can("can_reply"):
            return False, t(lang, "dispatch.need_reply_right")
        sender = ChatSender(self.bot, origin.chat_id, business_connection_id=info.connection_id, max_flood_wait=30)
        try:
            if reply.text:
                await sender.send_text(reply.text, entities=reply.entities)
            else:
                media = extract_media(reply)
                if media is None:
                    return False, t(lang, "ghost.reply_unsupported")
                await sender.send_media(media.media_type, media.file_id, caption=reply.caption, caption_entities=reply.caption_entities)
        except SEND_ERRORS as exc:
            logger.info("ghost reply failed: %s", exc)
            return False, explain(lang, exc) if isinstance(exc, TEMPORARY_ERRORS) else t(lang, "ghost.reply_failed")
        return True, t(lang, "ghost.reply_sent")

    async def mark_read(self, user_id: int, chat_id: int, message_id: int, lang: str) -> tuple[bool, str]:
        """Is the message marked as read, and what to tell the owner."""
        info = await self.business.active_for_user(user_id)
        if info is None:
            return False, t(lang, "ghost.no_connection")
        if not info.can("can_read_messages"):
            return False, t(lang, "ghost.need_read_right")
        try:
            await call_with_retry(lambda: self.bot.read_business_message(info.connection_id, chat_id, message_id), max_flood_wait=5)
        except SEND_ERRORS as exc:
            logger.info("ghost read failed: %s", exc)
            return False, explain(lang, exc) if isinstance(exc, TEMPORARY_ERRORS) else t(lang, "ghost.read_failed")
        return True, t(lang, "ghost.read_done")

    # --- vanishing own messages

    async def schedule_vanish(self, user_id: int, info: ConnectionInfo, message: Message) -> None:
        enabled, config = await self.modes.active(user_id, message.chat.id, VANISH)
        if not enabled:
            return
        planned = [message.message_id, int(time.time()) + int(config.get("delay") or MIN_VANISH), info.connection_id]

        def with_message(on: bool, config: dict[str, Any]) -> Mode:
            return on, {**config, "pending": [*pending_items(config), planned][-MAX_PENDING:]}

        await self.modes.change(user_id, message.chat.id, VANISH, with_message)

    async def process_vanish(self) -> int:
        """Scheduler job: delete the owner's messages whose time has come. Returns how many were deleted."""
        now = int(time.time())
        deleted = 0
        for user_id, chat_id, config in await self.modes.enabled_everywhere(VANISH):
            due = [item for item in pending_items(config) if item[1] <= now]
            if not due:
                continue
            try:
                deleted += await self._vanish_in_chat(user_id, chat_id, due)
            except Exception:
                logger.exception("vanish failed in chat %s", chat_id)  # the other chats must not wait for this one
        return deleted

    async def _vanish_in_chat(self, user_id: int, chat_id: int, due: list[list[Any]]) -> int:
        deleted = 0
        by_connection: dict[str, list[int]] = {}
        if await self.modes.is_active(user_id, chat_id, VANISH):  # otherwise the feature is switched off: the messages stay
            for message_id, _, connection_id in due:
                by_connection.setdefault(connection_id, []).append(message_id)
        postponed: set[tuple[int, str]] = set()
        for connection_id, ids in by_connection.items():
            for start in range(0, len(ids), 100):
                chunk = ids[start : start + 100]
                try:
                    await self.bot.delete_business_messages(business_connection_id=connection_id, message_ids=chunk)
                    deleted += len(chunk)
                except TEMPORARY_ERRORS as exc:
                    logger.info("vanish postponed in chat %s: %s", chat_id, exc)  # the next run tries again
                    postponed |= {(message_id, connection_id) for message_id in chunk}
                except TelegramAPIError as exc:
                    # Too old, already gone or the right was revoked: drop them, never retry forever.
                    logger.info("vanish delete failed in chat %s: %s", chat_id, exc)
        done = {(item[0], item[2]) for item in due} - postponed

        def without_done(on: bool, config: dict[str, Any]) -> Mode:
            return on, {**config, "pending": [item for item in pending_items(config) if (item[0], item[2]) not in done]}

        await self.modes.change(user_id, chat_id, VANISH, without_done)
        return deleted
