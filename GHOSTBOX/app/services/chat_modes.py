"""Per-chat feature modes (echo, sokrat, roast) stored in `chat_settings`, cached in memory.

A message in a connected chat is checked against every mode, so all modes of a chat are read
with one query and then kept: a quiet chat costs the database nothing.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from app.database.database import Database
from app.database.repositories import ChatSettingsRepo
from app.services.settings_service import SettingsService
from app.utils.cached_reads import CachedReads

ECHO = "echo"
SOKRAT = "sokrat"
ROAST = "roast"  # auto-roast: every partner message gets a roast
RHYME = "rhyme"  # every partner message gets a silly rhyme
ROLE = "role"  # the AI answers every partner message as a funny character
TWIN = "twin"  # the AI answers every partner message the way the owner writes
MEME = "meme"  # auto-memes: every partner message gets a meme picture
GHOST = "ghost"  # partner messages are copied to the owner's DM, replies go back from there
VANISH = "vanish"  # the owner's own messages in the chat are deleted after a delay
BURN = "burn"  # not a mode: the `.burn` messages of the chat that are still to be deleted; "on" while there are any
STALK = "stalk"  # dossier mode: notify when the partner returns after a silence or changes name
ANTIMAT = "antimat"  # messages with swear words are deleted (the partner's, or everyone's with own=True)
ANTIGIF = "antigif"  # stickers and GIFs are deleted (the partner's, or everyone's with own=True)
BAN = "ban"  # partner messages with the owner's forbidden words are deleted
WARN = "warn"  # the other person may send `count` more messages, then the chat is muted; `message` is the warning in the chat
NODELETE = "nodelete"  # the owner's messages come back into the chat when they are deleted
PIKMI = "pikmi"  # the owner's messages turn cute
SAY = "say"  # the owner's voice messages turn into round videos with the talking ghost
MIC = "mic"  # the owner's round videos get a funny sound
FEATURE_OF_MODE = {VANISH: GHOST, WARN: "mute"}  # every other mode is named like its feature

type Mode = tuple[bool, dict[str, Any]]  # is it on, its configuration
type Change = Callable[[bool, dict[str, Any]], Mode | None]  # the mode as it is -> as it must be (None: leave it)

NUMBERS = ("count", "delay", "last", "until", "message")
TEXTS = ("name", "username", "role", "voice", "portrait", "portrait_day")
MAX_NUMBER = 2**37  # as a time it is the year 6325: nothing real is bigger, and much bigger ones cannot be shown as a date


def _is_sound(key: str, value: Any) -> bool:
    if key in NUMBERS:
        return isinstance(value, int | float) and abs(value) < MAX_NUMBER
    return isinstance(value, str) if key in TEXTS else True


def usable(configuration: dict[str, Any]) -> dict[str, Any]:
    """Without damaged values: they count as never set, and the mode goes on with its defaults."""
    config = {key: value for key, value in configuration.items() if _is_sound(key, value)}
    if "words" in config:
        words = config["words"] if isinstance(config["words"], list) else []
        config["words"] = [word for word in words if isinstance(word, str) and word.strip()]
    if "samples" in config:
        samples = config["samples"] if isinstance(config["samples"], list) else []
        config["samples"] = [text for text in samples if isinstance(text, str) and text.strip()]
    return config


class ChatModes:
    def __init__(self, db: Database, settings: SettingsService) -> None:
        self.db = db
        self.settings = settings
        self._modes: CachedReads[tuple[int, int], dict[str, Mode]] = CachedReads(self._read, limit=20_000)  # (user, chat) -> by name
        self._lock = asyncio.Lock()  # changes run one after another, so none is lost and nothing comes back on by itself

    async def _read(self, key: tuple[int, int]) -> dict[str, Mode]:
        async with self.db.session() as s:
            rows = await ChatSettingsRepo(s).for_chat(*key)
        return {row.feature: (bool(row.is_enabled), usable(row.configuration)) for row in rows}

    async def get(self, user_id: int, chat_id: int, feature: str) -> Mode:
        modes = await self._modes.get((user_id, chat_id)) or {}
        return modes.get(feature, (False, {}))

    async def is_enabled(self, user_id: int, chat_id: int, feature: str) -> bool:
        return (await self.get(user_id, chat_id, feature))[0]

    async def active(self, user_id: int, chat_id: int, feature: str) -> Mode:
        """Like `get`, for the code that acts in the chat: a mode is paused while its feature is switched off in the settings."""
        enabled, config = await self.get(user_id, chat_id, feature)
        if enabled:
            enabled = (await self.settings.prefs(user_id)).feature_on(FEATURE_OF_MODE.get(feature, feature))
        return enabled, config

    async def is_active(self, user_id: int, chat_id: int, feature: str) -> bool:
        return (await self.active(user_id, chat_id, feature))[0]

    async def set(self, user_id: int, chat_id: int, feature: str, enabled: bool, configuration: dict[str, Any] | None = None) -> None:
        async with self._lock:
            await self._write(user_id, chat_id, feature, enabled, configuration)

    async def _write(self, user_id: int, chat_id: int, feature: str, enabled: bool, configuration: dict[str, Any] | None) -> None:
        async with self.db.session() as s:
            await ChatSettingsRepo(s).set(user_id, chat_id, feature, enabled, configuration)
        self._modes.forget((user_id, chat_id))

    async def change(self, user_id: int, chat_id: int, feature: str, change: Change) -> Mode:
        """Save what `change` makes of the mode as it is now. For a new value that depends on the old one. Returns the old mode."""
        async with self._lock:
            before = await self.get(user_id, chat_id, feature)
            after = change(*before)
            if after is not None:
                await self._write(user_id, chat_id, feature, *after)
        return before

    async def update_config(self, user_id: int, chat_id: int, feature: str, **changes: Any) -> None:
        await self.change(user_id, chat_id, feature, lambda enabled, config: (enabled, {**config, **changes}))

    async def enabled_everywhere(self, feature: str) -> list[tuple[int, int, dict[str, Any]]]:
        """(user_id, chat_id, configuration) of every chat where `feature` is on, for background jobs."""
        async with self.db.session() as s:
            rows = await ChatSettingsRepo(s).enabled_with_feature(feature)
        return [(row.user_id, row.chat_id, usable(row.configuration)) for row in rows]

    async def disable_all(self, user_id: int, chat_id: int | None = None) -> int:
        async with self._lock:
            async with self.db.session() as s:
                count = await ChatSettingsRepo(s).disable_all(user_id, chat_id)
            self.forget_user(user_id)
        return count

    async def erase_twin(self, user_id: int, chat_id: int | None = None) -> None:
        async with self._lock:
            async with self.db.session() as s:
                await ChatSettingsRepo(s).erase_twin(user_id, chat_id)
            self.forget_user(user_id)

    def forget_user(self, user_id: int) -> None:
        self._modes.forget_where(lambda key, _: key[0] == user_id)
