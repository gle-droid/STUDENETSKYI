"""A menu screen = banner picture + HTML caption + inline keyboard, shown in one message.

Navigation edits that single message (caption, or picture + caption), like menus in
popular Telegram bots, instead of sending a new message for every button press.
"""

from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import FSInputFile, InlineKeyboardMarkup, InputMediaPhoto, Message

from app.ui.banners import BannerStore
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

CAPTION_LIMIT = 1024
_TAG_RE = re.compile(r"<[^>]+>")


def visible_length(text: str) -> int:
    """Length Telegram counts for an HTML caption (tags removed, entities decoded)."""
    return len(html.unescape(_TAG_RE.sub("", text)))


@dataclass(frozen=True)
class Screen:
    banner: str
    text: str
    markup: InlineKeyboardMarkup | None = None


class ScreenPresenter:
    def __init__(self, bot: Bot, banners: BannerStore) -> None:
        self.bot = bot
        self.banners = banners
        self._shown: RecentDict[tuple[int, int], str] = RecentDict(50_000)

    def _remember(self, message: Message, banner: str, lang: str) -> None:
        self._shown[(message.chat.id, message.message_id)] = banner
        if message.photo:
            self.banners.remember(banner, lang, message.photo[-1].file_id)

    async def _photo(self, banner: str, lang: str) -> str | FSInputFile:
        file_id = self.banners.file_id(banner, lang)
        if file_id:
            return file_id
        path = await self.banners.path(banner, lang)
        return FSInputFile(path, filename=path.name)

    async def show(self, chat_id: int, lang: str, screen: Screen, edit: Message | None = None) -> Message | None:
        if visible_length(screen.text) > CAPTION_LIMIT:
            # Long texts do not fit under a picture: show them as a normal message.
            return await self._text(chat_id, screen, edit)
        if edit is not None and edit.photo:
            try:
                if self._shown.get((edit.chat.id, edit.message_id)) == screen.banner:
                    await self.bot.edit_message_caption(
                        chat_id=edit.chat.id, message_id=edit.message_id, caption=screen.text, reply_markup=screen.markup
                    )
                    return edit
                result = await self.bot.edit_message_media(
                    chat_id=edit.chat.id,
                    message_id=edit.message_id,
                    media=InputMediaPhoto(media=await self._photo(screen.banner, lang), caption=screen.text, parse_mode="HTML"),
                    reply_markup=screen.markup,
                )
                if isinstance(result, Message):
                    self._remember(result, screen.banner, lang)
                    return result
                self._shown[(edit.chat.id, edit.message_id)] = screen.banner
                return edit
            except TelegramBadRequest as exc:
                if "not modified" in str(exc).lower():
                    return edit
                logger.info("cannot edit menu message, sending a new one: %s", exc)
                self.banners.forget(screen.banner, lang)
            except OSError:
                logger.exception("no picture for the menu")  # e.g. the disk is full: the menu works without it
                return await self._text(chat_id, screen, None)
        return await self._send(chat_id, lang, screen)

    async def _send(self, chat_id: int, lang: str, screen: Screen) -> Message | None:
        for attempt in range(2):
            try:
                message = await self.bot.send_photo(
                    chat_id=chat_id, photo=await self._photo(screen.banner, lang), caption=screen.text, reply_markup=screen.markup
                )
                self._remember(message, screen.banner, lang)
                return message
            except TelegramBadRequest as exc:
                if attempt == 0 and "file" in str(exc).lower():
                    self.banners.forget(screen.banner, lang)  # stale file_id: upload again
                    continue
                logger.warning("send_photo failed (%s); falling back to text", exc)
                return await self._text(chat_id, screen, None)
            except TelegramForbiddenError:
                return None
            except OSError:
                logger.exception("no picture for the menu")
                return await self._text(chat_id, screen, None)
        return None

    async def _text(self, chat_id: int, screen: Screen, edit: Message | None) -> Message | None:
        if edit is not None and not edit.photo:
            try:
                await self.bot.edit_message_text(
                    chat_id=edit.chat.id, message_id=edit.message_id, text=screen.text, reply_markup=screen.markup
                )
                return edit
            except TelegramBadRequest as exc:
                if "not modified" in str(exc).lower():
                    return edit
        try:
            return await self.bot.send_message(chat_id=chat_id, text=screen.text, reply_markup=screen.markup)
        except TelegramForbiddenError:
            return None
