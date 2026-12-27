"""A menu screen: a film, a text and buttons in one message that changes in place.

It is a Telegram rich message, so the buttons are part of the bubble. An app that cannot show such messages gets the
ordinary kind instead (the film with a caption, the buttons under it): the person switches with /simple, because Telegram
does not tell bots what app somebody uses. A rich message that Telegram refuses is also replaced by an ordinary one.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramNotFound
from aiogram.types import (
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaAnimation,
    InputRichBlockAnchor,
    InputRichBlockAnimation,
    InputRichBlockDetails,
    InputRichBlockFooter,
    InputRichBlockUnion,
    InputRichMessage,
    Message,
    RichBlockAnimation,
    RichBlockButtons,
    RichTextUnion,
)

from app.i18n import t
from app.keyboards.common import PRIMARY, btn
from app.ui.banners import HEIGHT, WIDTH, BannerStore
from app.ui.icons import IconStore
from app.ui.rich import HEADING_SIZE, buttons_block, text_blocks
from app.utils.locks import KeyedLock
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

CAPTION_LIMIT = 1024
# An iPhone starts a film in a rich message only if it has the whole film at the moment it draws the message. The first time the
# film is still on its way, and the picture stands still. So a moment later the bot changes the message in a way nobody sees (the
# name of an anchor): the app draws it again, and the film goes. Two changes are enough for a film in a chat, the second one is
# for a slow line: from then on the phone has the film. On Android a change starts the film from the beginning, therefore the
# second one comes when the film ends.
WAKE_AFTER = (1.5, 5.0)  # seconds: after the menu is shown, and after the first change
WAKE_TIMEOUT = 3  # seconds: a person who has pressed a button waits for a change that is on its way
_TAG_RE = re.compile(r"<[^>]+>")

Row = Sequence[InlineKeyboardButton] | str  # a string is a small title over the rows below it
Answer = Awaitable[Message | bool]


def visible_length(text: str) -> int:
    """Length Telegram counts for an HTML caption (tags removed, entities decoded)."""
    return len(html.unescape(_TAG_RE.sub("", text)))


def _has_banner(message: Message) -> bool:
    return bool(message.rich_message or message.animation or message.photo)  # a picture: the menus of older versions


def _as_text(line: str) -> str:
    """A table row without a table: "name: value", or "one / two / three" for a header."""
    name, *values = line.split("\t")
    return f"{name}: {' / '.join(values)}" if name and values else " / ".join(values) or name


@dataclass(frozen=True)
class Fold:
    """More text behind «ℹ️ Подробнее»: it unfolds in place, and in an ordinary menu two buttons show and hide it."""

    text: str
    more: str  # callback data of these buttons
    less: str
    is_open: bool = False


@dataclass(frozen=True)
class Screen:
    """`text` is Telegram HTML laid out as `app.ui.rich` describes."""

    banner: str
    text: str
    rows: Sequence[Row] = ()
    fold: Fold | None = None

    def blocks(self, lang: str, icons: IconStore | None = None) -> list[InputRichBlockUnion]:
        blocks = text_blocks(icons.text(self.text) if icons else self.text)
        if self.fold is not None:
            summary, more = t(lang, "card.btn_details"), text_blocks(icons.text(self.fold.text) if icons else self.fold.text, HEADING_SIZE)
            blocks.append(InputRichBlockDetails(summary=summary, blocks=more, is_open=self.fold.is_open or None))
        for row in self.rows:
            blocks.append(InputRichBlockFooter(text=row) if isinstance(row, str) else buttons_block(row, icons.label if icons else str))
        return blocks

    @property
    def caption(self) -> str:
        text = self.text
        if self.fold is not None and self.fold.is_open:  # both would be too long for a caption
            text = text.split("\n", 1)[0] + "\n\n" + self.fold.text
        return "\n".join(_as_text(line) for line in text.split("\n"))

    def keyboard(self, lang: str, icons: IconStore | None = None) -> InlineKeyboardMarkup | None:
        rows = [list(row) for row in self.rows if not isinstance(row, str)]
        if self.fold is not None:
            label, data = ("card.btn_short", self.fold.less) if self.fold.is_open else ("card.btn_details", self.fold.more)
            rows.insert(0, [btn(t(lang, label), data, PRIMARY)])
        if icons:
            rows = [[icons.button(button) for button in row] for row in rows]
        return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


class ScreenPresenter:
    def __init__(self, bot: Bot, banners: BannerStore, icons: IconStore) -> None:
        self.bot = bot
        self.banners = banners
        self.icons = icons
        self.simple: RecentDict[int, bool] = RecentDict(50_000)  # who has chosen the ordinary menu (the middleware keeps it up to date)
        self.sent_rich: RecentDict[int, bool] = RecentDict(50_000)  # who has just got a new rich menu (the middleware takes them out)
        self._ordinary_menus: RecentDict[tuple[int, int], Path | None] = RecentDict(50_000)  # the ordinary menus and the film in each
        self.wake_after: tuple[float, ...] = WAKE_AFTER
        self._changing = KeyedLock()  # one change of a chat's menu at a time: the last one stays on the screen
        self._waking: dict[int, asyncio.Task[None]] = {}  # starts the film of the menu shown last in a chat
        self._woken: RecentDict[tuple[int, str], int] = RecentDict(50_000)  # how many times a film has been started in a chat

    async def show(self, chat_id: int, lang: str, screen: Screen, edit: Message | None = None) -> Message | None:
        """Show the screen in place of the menu `edit`, or as a new message. None: the person has blocked the bot."""
        async with self._changing.of(chat_id):
            self._stop_waking(chat_id)
            with self.icons.menu_is_sent():
                return await self._show(chat_id, lang, screen, edit)

    async def _show(self, chat_id: int, lang: str, screen: Screen, edit: Message | None) -> Message | None:
        film = self.banners.path(screen.banner, lang)
        if film is None:
            logger.error("no film for the screen %r", screen.banner)
        kinds = [self._text]
        if film is not None and visible_length(screen.caption) <= CAPTION_LIMIT:
            kinds.insert(0, self._ordinary)
        if not self.simple.get(chat_id):
            kinds.insert(0, self._rich)
        has_icons = _has_icons(screen.blocks(lang, self.icons))
        shown: Message | None = None  # a menu that has come out without any emoji
        for kind in kinds:
            for icons in (self.icons, None) if has_icons else (None,):
                try:
                    message = await kind(chat_id, lang, screen, edit, film, icons)
                except TelegramForbiddenError:
                    return None
                except (TelegramBadRequest, TelegramNotFound) as exc:
                    logger.warning("menu %r: Telegram refused %s: %s", screen.banner, kind.__name__, exc)
                    continue
                if icons is not None and message is not edit and _lost_icons(message, screen, icons):
                    logger.warning("menu %r: Telegram has left our emoji out of %s", screen.banner, kind.__name__)
                    icons.refused()
                    self._stop_waking(chat_id)
                    edit = shown = message  # the same menu again, with the ordinary emoji
                    continue
                if has_icons and icons is None and shown is None:
                    self.icons.refused()
                elif icons is not None and message is not edit:
                    icons.taken()
                return message
        return shown

    # -------------------------------------------------------------- kinds of menu
    async def _rich(
        self, chat_id: int, lang: str, screen: Screen, edit: Message | None, film: Path | None, icons: IconStore | None
    ) -> Message:
        blocks = screen.blocks(lang, icons)

        def content(media: InputMediaAnimation | None, turn: int = 0) -> InputRichMessage:
            if media is None:
                return InputRichMessage(blocks=blocks)
            return InputRichMessage(blocks=[InputRichBlockAnimation(animation=media), *blocks, InputRichBlockAnchor(name=f"film{turn}")])

        def change(menu: Message) -> Answer:
            where = {"chat_id": menu.chat.id, "message_id": menu.message_id}
            return self._with_film(film, lambda media: self.bot.edit_message_text(**where, rich_message=content(media)))

        def send() -> Answer:
            return self._with_film(film, lambda media: self.bot.send_rich_message(chat_id=chat_id, rich_message=content(media)))

        message = await self._put(edit, change if edit is not None and edit.rich_message else None, send)
        if edit is None or message.message_id != edit.message_id:
            self.sent_rich[chat_id] = True
        if film is not None and (file_id := self.banners.file_id(film)):
            menu = {"chat_id": chat_id, "message_id": message.message_id}
            self._wake(
                chat_id,
                film,
                lambda turn: self.bot.edit_message_text(**menu, rich_message=content(_media(file_id), turn)),
                changes=1 if screen.fold else 2,  # on Android a change closes what the person has unfolded
            )
        return message

    async def _ordinary(
        self, chat_id: int, lang: str, screen: Screen, edit: Message | None, film: Path | None, icons: IconStore | None
    ) -> Message:
        caption, markup = icons.text(screen.caption) if icons else screen.caption, screen.keyboard(lang, icons)

        def captioned(media: InputMediaAnimation | None) -> InputMediaAnimation:
            assert media is not None
            return media.model_copy(update={"caption": caption, "parse_mode": "HTML"})

        def change(menu: Message) -> Answer:
            where = {"chat_id": menu.chat.id, "message_id": menu.message_id}
            if self._ordinary_menus.get(_key(menu)) == film:
                return self.bot.edit_message_caption(**where, caption=caption, reply_markup=markup)
            return self._with_film(film, lambda media: self.bot.edit_message_media(**where, media=captioned(media), reply_markup=markup))

        def send() -> Answer:
            size = {"width": WIDTH, "height": HEIGHT}
            return self._with_film(
                film,
                lambda media: self.bot.send_animation(
                    chat_id=chat_id, animation=captioned(media).media, **size, caption=caption, reply_markup=markup
                ),
            )

        message = await self._put(edit, change if edit is not None and self.is_menu(edit) else None, send)
        self._ordinary_menus[_key(message)] = film
        return message

    async def _text(
        self, chat_id: int, lang: str, screen: Screen, edit: Message | None, film: Path | None, icons: IconStore | None
    ) -> Message:
        """A text that does not fit under a film."""
        text, markup = icons.text(screen.caption) if icons else screen.caption, screen.keyboard(lang, icons)

        def change(menu: Message) -> Answer:
            return self.bot.edit_message_text(chat_id=menu.chat.id, message_id=menu.message_id, text=text, reply_markup=markup)

        def send() -> Answer:
            return self.bot.send_message(chat_id=chat_id, text=text, reply_markup=markup)

        own_text = edit is not None and self.is_menu(edit) and not _has_banner(edit)
        message = await self._put(edit, change if own_text else None, send)
        self._ordinary_menus[_key(message)] = None
        return message

    def is_menu(self, message: Message) -> bool:
        """Reminders and notices also have buttons, but they are plain text."""
        return _has_banner(message) or _key(message) in self._ordinary_menus

    # -------------------------------------------------------------- films on an iPhone
    def _wake(self, chat_id: int, film: Path, change: Callable[[int], Answer], changes: int) -> None:
        key = (chat_id, film.name)
        left = len(self.wake_after) - self._woken.get(key, 0)
        pauses = self.wake_after[: min(left, changes)] if left > 0 else ()

        async def wake() -> None:
            try:
                for pause in pauses:
                    await asyncio.sleep(pause)
                    async with self._changing.of(chat_id), asyncio.timeout(WAKE_TIMEOUT):
                        turn = self._woken[key] = self._woken.get(key, 0) + 1
                        await change(turn)
            except (TelegramAPIError, TimeoutError) as exc:  # the menu is gone, the bot is blocked, the line is bad
                useless = "not modified" in str(exc)  # Telegram does not count an anchor as a change any more: this has to be done anew
                logger.log(logging.WARNING if useless else logging.DEBUG, "the film %s is not started: %s", film.name, exc)
            finally:
                if self._waking.get(chat_id) is asyncio.current_task():
                    del self._waking[chat_id]

        if pauses:
            self._waking[chat_id] = asyncio.create_task(wake(), name=f"film:{chat_id}")

    def _stop_waking(self, chat_id: int) -> None:
        if waking := self._waking.pop(chat_id, None):
            waking.cancel()

    async def shutdown(self) -> None:
        for waking in self._waking.values():
            waking.cancel()
        await asyncio.gather(*self._waking.values(), return_exceptions=True)

    # -------------------------------------------------------------- sending
    async def _put(self, edit: Message | None, change: Callable[[Message], Answer] | None, send: Callable[[], Answer]) -> Message:
        """Change the menu that is there. If it cannot become this one, send a new message and remove the old."""
        if edit is not None and change is not None:
            try:
                result = await change(edit)
                return result if isinstance(result, Message) else edit
            except TelegramBadRequest as exc:
                if "not modified" in str(exc).lower():
                    return edit
                logger.info("cannot change the menu message, sending a new one: %s", exc)
        message = await send()
        assert isinstance(message, Message)
        if edit is not None and self.is_menu(edit):
            with suppress(TelegramAPIError):  # it may be older than two days or deleted already
                await self.bot.delete_message(edit.chat.id, edit.message_id)
        return message

    async def _with_film(self, film: Path | None, call: Callable[[InputMediaAnimation | None], Answer]) -> Message | bool:
        if film is None:
            return await call(None)
        if file_id := self.banners.file_id(film):
            try:
                return await call(_media(file_id))
            except TelegramBadRequest as exc:
                if "file" not in str(exc).lower():
                    raise
                self.banners.forget(film)  # Telegram does not know it any more: upload the film again
        result = await call(_media(FSInputFile(film)))
        if isinstance(result, Message) and (file_id := _film_id(result)):
            self.banners.remember(film, file_id)
        return result


def _has_icons(blocks: list[InputRichBlockUnion]) -> bool:
    """Is there an emoji of ours on a button or in a text?"""
    return any('"custom_emoji_id"' in block.model_dump_json() for block in blocks)


def _lost_icons(message: Message, screen: Screen, icons: IconStore) -> bool:
    """Telegram has taken the menu but left our emoji out without a word: a button has only its text, and no emoji at all."""
    bare = {icon.rest for row in screen.rows if not isinstance(row, str) for button in row if (icon := icons.split(button.text))}
    if message.rich_message:
        rows = [block.buttons for block in message.rich_message.blocks if isinstance(block, RichBlockButtons)]
        return any(_words(button.text) in bare for row in rows for button in row)
    markup = message.reply_markup
    return markup is not None and any(b.text in bare and not b.icon_custom_emoji_id for row in markup.inline_keyboard for b in row)


def _words(text: RichTextUnion) -> str:
    """The text of a button. An emoji of ours counts as a sign, whatever stands for it."""
    if isinstance(text, list):
        return "".join(map(_words, text)).strip()
    return text if isinstance(text, str) else "*"


def _key(message: Message) -> tuple[int, int]:
    return message.chat.id, message.message_id


def _media(source: str | FSInputFile) -> InputMediaAnimation:
    return InputMediaAnimation(media=source, width=WIDTH, height=HEIGHT)


def _film_id(message: Message) -> str | None:
    if message.animation:
        return message.animation.file_id
    blocks = message.rich_message.blocks if message.rich_message else []
    return next((block.animation.file_id for block in blocks if isinstance(block, RichBlockAnimation)), None)
