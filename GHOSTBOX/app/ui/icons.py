"""The bot's own animated emoji on the buttons of the menu.

They are ready-made files (sources in `design/banners`): `assets/icons/<name>.webm`, and `icons.json` says which ordinary emoji each
one stands for. Telegram shows them only from a set, so the bot makes one that belongs to its admin, once, and later finds it by name.
Texts and buttons are written with ordinary emoji; ours take their place at the very end, when a menu is sent.

A bot may use such emoji if its owner has Telegram Premium. While Telegram does not take them, the menu has the ordinary ones.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter
from aiogram.types import FSInputFile, InlineKeyboardButton, InputSticker, RichTextCustomEmoji, RichTextUnion

logger = logging.getLogger(__name__)

FOLDER = Path(__file__).resolve().parent.parent / "assets" / "icons"
SET_NAME = "ghostbox1_by_{username}"  # a changed picture needs a set with a new number: a new emoji is added to the old one
SET_TITLE = "GHOSTBOX"
PAUSE = 0.5  # seconds between two uploads
REFUSED_FOR = 3600  # seconds without our emoji after Telegram has not taken them: the owner may get Premium later
# These look the same as another one of ours.
ALIASES = {"🔄": "🔁", "♻": "🔁", "📢": "📣", "👥": "🤝", "💾": "📦"}
_HEADING_RE = re.compile(r"^<b>(\S+) ")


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

    # -------------------------------------------------------------- the set in Telegram
    def use(self, ids: dict[str, str]) -> None:
        """`ids`: ordinary emoji -> custom_emoji_id of ours."""
        self._ids = ids

    def _missing(self) -> list[str]:
        return [emoji for emoji in self.files if plain(emoji) not in self._ids]

    async def load(self, bot: Bot, owner_id: int, username: str) -> None:
        """Find the set, or make it, or add what it lacks. It is called again from time to time until everything is there."""
        if not self._missing() or time.monotonic() < self._wait_until:
            return
        name = SET_NAME.format(username=username)
        try:
            exists = await self._read(bot, name)
            if not (missing := self._missing()):
                return
            for emoji in missing:
                sticker = InputSticker(sticker=FSInputFile(self.files[emoji]), format="video", emoji_list=[emoji])
                try:
                    if exists:
                        await bot.add_sticker_to_set(owner_id, name, sticker)
                    else:
                        await bot.create_new_sticker_set(owner_id, name, SET_TITLE, [sticker], sticker_type="custom_emoji")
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
            await self._read(bot, name)
        logger.info("emoji of the bot: %d of %d", len(self.files) - len(self._missing()), len(self.files))

    async def _read(self, bot: Bot, name: str) -> bool:
        """False: there is no such set."""
        try:
            found = await bot.get_sticker_set(name)
        except TelegramBadRequest:
            return False
        self.use({plain(s.emoji): s.custom_emoji_id for s in found.stickers if s.emoji and s.custom_emoji_id})
        return True

    # -------------------------------------------------------------- in a menu
    def refused(self) -> None:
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

    def heading(self, text: str) -> str:
        """The same for the first line of a screen, in HTML."""
        match = _HEADING_RE.match(text)
        icon = self.split(f"{match[1]} ") if match else None
        if icon is None:
            return text
        return f'<b><tg-emoji emoji-id="{icon.id}">{icon.emoji}</tg-emoji>{text[len("<b>") + len(icon.emoji) :]}'

    def label(self, text: str) -> RichTextUnion:
        """The text of a button inside a rich message."""
        icon = self.split(text)
        return text if icon is None else [RichTextCustomEmoji(custom_emoji_id=icon.id, alternative_text=icon.emoji), f" {icon.rest}"]

    def button(self, button: InlineKeyboardButton) -> InlineKeyboardButton:
        """An ordinary button."""
        icon = self.split(button.text)
        return button if icon is None else button.model_copy(update={"text": icon.rest, "icon_custom_emoji_id": icon.id})
