"""The bot's own animated emoji on the buttons of the menu.

They are ready-made files (sources in `design/banners`): `assets/icons/<name>.webm`, and `icons.json` says which ordinary emoji each
one stands for. Telegram shows them only from a set, so the bot makes one that belongs to its admin, once, and later finds it by name.
Texts and buttons are written with ordinary emoji; ours take their place at the very end, when a menu or an answer is sent.

A bot may use such emoji if its owner has Telegram Premium. While Telegram does not take them, the menu has the ordinary ones.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from aiogram import Bot
from aiogram.client.default import Default
from aiogram.client.session.middlewares.base import NextRequestMiddlewareType
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter
from aiogram.methods import Response, TelegramMethod
from aiogram.methods.base import TelegramType
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, InputSticker, RichTextCustomEmoji, RichTextUnion

logger = logging.getLogger(__name__)

FOLDER = Path(__file__).resolve().parent.parent / "assets" / "icons"
SET_NAME = "ghostbox2_by_{username}"  # a changed picture needs a set with a new number: a new emoji is added to the old one
SET_TITLE = "GHOSTBOX · @{username}"  # people see it when they press an emoji in a chat; 64 characters at most
PAUSE = 0.5  # seconds between two uploads
REFUSED_FOR = 3600  # seconds without our emoji after Telegram has not taken them: the owner may get Premium later
# These look the same as another one of ours.
ALIASES = {"🔄": "🔁", "♻": "🔁", "📢": "📣", "👥": "🤝", "💾": "📦", "📅": "🗓", "🕐": "🕒", "🛑": "⛔"}
# An emoji that begins a line, a point of a list or a cell of a table: these are the bot's own. Others may be a part of somebody's name.
_START_RE = re.compile(r"((?:^|\t)(?:• )?(?:<(?!tg-emoji)[^<>]+>)*)([^\w\s<>&]{1,3})(?= )")
_QUOTES = re.compile(r"<(/?)(?:blockquote|pre|code)\b|([«»])")  # the words of people and what is to be copied stand in these
_menu_is_sent: ContextVar[bool] = ContextVar("menu_is_sent", default=False)


def plain(emoji: str) -> str:
    """Without the sign "draw it in colour", which some have and some lose on the way."""
    return emoji.replace("\N{VARIATION SELECTOR-16}", "")


@dataclass(frozen=True)
class Icon:
    id: str
    emoji: str  # the ordinary one
    rest: str  # the text after it


class IconStore:
    def __init__(self, folder: Path = FOLDER, pause: float = PAUSE) -> None:
        names: dict[str, str] = json.loads((folder / "icons.json").read_text("utf-8"))
        self.files = {emoji: folder / f"{name}.webm" for name, emoji in names.items()}
        self.pause = pause
        self._ids: dict[str, str] = {}
        self._refused_until = 0.0
        self._wait_until = 0.0
        self._link: str | None = None
        self._taken = False  # Telegram has taken a menu with our emoji: answers may have them too

    # -------------------------------------------------------------- the set in Telegram
    def use(self, ids: dict[str, str]) -> None:
        """`ids`: ordinary emoji -> custom_emoji_id of ours."""
        self._ids = ids

    @property
    def link(self) -> str | None:
        """Where anybody can take the emoji for themselves, when all of them are there."""
        return None if self._missing() else self._link

    def _missing(self) -> list[str]:
        return [emoji for emoji in self.files if plain(emoji) not in self._ids]

    async def load(self, bot: Bot, owner_id: int, username: str) -> None:
        """Find the set, or make it, or add what it lacks. It is called again from time to time until everything is there."""
        if not self._missing() or time.monotonic() < self._wait_until:
            return
        name, title = SET_NAME.format(username=username), SET_TITLE.format(username=username)
        self._link = f"https://t.me/addemoji/{name}"
        try:
            exists = await self._read(bot, name, title)
            if not (missing := self._missing()):
                return
            for emoji in missing:
                sticker = InputSticker(sticker=FSInputFile(self.files[emoji]), format="video", emoji_list=[emoji])
                try:
                    if exists:
                        await bot.add_sticker_to_set(owner_id, name, sticker)
                    else:
                        await bot.create_new_sticker_set(owner_id, name, title, [sticker], sticker_type="custom_emoji")
                        exists = True
                except TelegramBadRequest as exc:
                    logger.warning("emoji %s is not in the set: %s", self.files[emoji].stem, exc)
                    if not exists:
                        return
                await asyncio.sleep(self.pause)
        except TelegramRetryAfter as exc:
            self._wait_until = time.monotonic() + exc.retry_after
            logger.info("the emoji go on in %d s: Telegram's limit", exc.retry_after)
        except TelegramAPIError as exc:
            logger.warning("the emoji are not ready: %s", exc)
            return
        with suppress(TelegramAPIError):
            await self._read(bot, name, title)
        logger.info("emoji of the bot: %d of %d", len(self.files) - len(self._missing()), len(self.files))

    async def _read(self, bot: Bot, name: str, title: str) -> bool:
        """False: there is no such set."""
        try:
            found = await bot.get_sticker_set(name)
        except TelegramBadRequest:
            return False
        self.use({plain(s.emoji): s.custom_emoji_id for s in found.stickers if s.emoji and s.custom_emoji_id})
        if found.title != title:
            with suppress(TelegramAPIError):  # the emoji work under any title
                await bot.set_sticker_set_title(name, title)
        return True

    # -------------------------------------------------------------- in a menu
    def taken(self) -> None:
        self._taken = True

    def refused(self) -> None:
        self._taken = False
        self._refused_until = time.monotonic() + REFUSED_FOR
        logger.warning("Telegram does not take the bot's own emoji (does its owner have Premium?): ordinary ones for an hour")

    def split(self, text: str) -> Icon | None:
        """The emoji at the beginning of a text, if there is one of ours for it."""
        emoji, space, rest = text.partition(" ")
        key = plain(emoji)
        found = self._ids.get(key) or self._ids.get(ALIASES.get(key, ""))
        if not found or not space or time.monotonic() < self._refused_until:
            return None
        return Icon(found, emoji, rest)

    def text(self, text: str) -> str:
        """The same for a text in HTML: the emoji at the beginning of every line, but not in the words of people."""

        def ours(match: re.Match[str]) -> str:
            icon = self.split(f"{match[2]} ")
            return match[0] if icon is None else f'{match[1]}<tg-emoji emoji-id="{icon.id}">{icon.emoji}</tg-emoji>'

        lines, depth = [], 0
        for line in text.split("\n"):
            quotes = list(_QUOTES.finditer(line))
            opens_with_quote = bool(quotes) and not line[: quotes[0].start()].strip()
            lines.append(line if depth or opens_with_quote else _START_RE.sub(ours, line))
            for quote in quotes:
                depth = max(0, depth + (-1 if quote[1] or quote[2] == "»" else 1))
        return "\n".join(lines)

    def label(self, text: str) -> RichTextUnion:
        """The text of a button inside a rich message."""
        icon = self.split(text)
        return text if icon is None else [RichTextCustomEmoji(custom_emoji_id=icon.id, alternative_text=icon.emoji), f" {icon.rest}"]

    def button(self, button: InlineKeyboardButton) -> InlineKeyboardButton:
        """An ordinary button."""
        icon = self.split(button.text)
        return button if icon is None else button.model_copy(update={"text": icon.rest, "icon_custom_emoji_id": icon.id})

    # -------------------------------------------------------------- in every other message
    @contextmanager
    def menu_is_sent(self) -> Iterator[None]:
        """A menu puts them in itself and looks at what came out."""
        token = _menu_is_sent.set(True)
        try:
            yield
        finally:
            _menu_is_sent.reset(token)

    async def in_answers(
        self, make_request: NextRequestMiddlewareType[TelegramType], bot: Bot, method: TelegramMethod[TelegramType]
    ) -> Response[TelegramType]:
        """Our emoji in what the bot says as itself. What it sends for somebody stays as that person has written it."""
        if (changed := self._with_icons(bot, method)) is None:
            return await make_request(bot, method)
        try:
            return await make_request(bot, changed)
        except TelegramBadRequest as exc:
            if "not modified" in str(exc):
                raise
            result = await make_request(bot, method)  # if this is refused too, the emoji have nothing to do with it
            self.refused()
            return result

    def _with_icons(self, bot: Bot, method: TelegramMethod[TelegramType]) -> TelegramMethod[TelegramType] | None:
        if not self._taken or _menu_is_sent.get() or getattr(method, "business_connection_id", None):
            return None
        mode = getattr(method, "parse_mode", None)
        if isinstance(mode, Default):
            mode = bot.default[mode.name]
        update: dict[str, object] = {}
        for name, entities in (("text", "entities"), ("caption", "caption_entities")):
            value = getattr(method, name, None)
            if mode == "HTML" and isinstance(value, str) and hasattr(method, entities) and not getattr(method, entities):
                if (text := self.text(value)) != value:
                    update[name] = text
        markup = getattr(method, "reply_markup", None)
        if isinstance(markup, InlineKeyboardMarkup):
            rows = [[self.button(button) for button in row] for row in markup.inline_keyboard]
            if rows != markup.inline_keyboard:
                update["reply_markup"] = InlineKeyboardMarkup(inline_keyboard=rows)
        return method.model_copy(update=update) if update else None
