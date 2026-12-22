"""Per-chat feature modes (echo, sokrat, roast) stored in `chat_settings`, cached in memory.

These checks run for every incoming business message, so the cache avoids a database
round-trip per message.
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.database.database import Database
from app.database.repositories import ChatSettingsRepo

ECHO = "echo"
SOKRAT = "sokrat"
ROAST = "roast"  # auto-roast: every partner message gets a roast
MEME = "meme"  # auto-memes: every partner message gets a meme picture
GHOST = "ghost"  # partner messages are copied to the owner's DM, replies go back from there
VANISH = "vanish"  # the owner's own messages in the chat are deleted after a delay
STALK = "stalk"  # dossier mode: notify when the partner returns after a silence or changes name
ANTIMAT = "antimat"  # messages with swear words are deleted (the partner's, or everyone's with own=True)
BAN = "ban"  # partner messages with the owner's forbidden words are deleted
CHAT_MODE_FEATURES = (ECHO, SOKRAT, ROAST, MEME)


class ChatModes:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._cache: dict[tuple[int, int, str], tuple[bool, dict[str, Any]]] = {}
        self._writes = 0  # a read that overlapped a write must not put the old value into the cache
        self._lock = asyncio.Lock()  # a counter update must not turn a mode back on that was switched off meanwhile

    async def get(self, user_id: int, chat_id: int, feature: str) -> tuple[bool, dict[str, Any]]:
        key = (user_id, chat_id, feature)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        writes = self._writes
        async with self.db.session() as s:
            row = await ChatSettingsRepo(s).get(user_id, chat_id, feature)
        value = (bool(row.is_enabled), dict(row.configuration or {})) if row else (False, {})
        if len(self._cache) > 50_000:
            self._cache.clear()
        if writes == self._writes:
            self._cache[key] = value
        return value

    async def is_enabled(self, user_id: int, chat_id: int, feature: str) -> bool:
        return (await self.get(user_id, chat_id, feature))[0]

    async def set(self, user_id: int, chat_id: int, feature: str, enabled: bool, configuration: dict[str, Any] | None = None) -> None:
        async with self._lock:
            await self._write(user_id, chat_id, feature, enabled, configuration)

    async def _write(self, user_id: int, chat_id: int, feature: str, enabled: bool, configuration: dict[str, Any] | None) -> None:
        async with self.db.session() as s:
            row = await ChatSettingsRepo(s).set(user_id, chat_id, feature, enabled, configuration)
            value = (row.is_enabled, dict(row.configuration or {}))
        self._writes += 1
        self._cache[(user_id, chat_id, feature)] = value

    async def update_config(self, user_id: int, chat_id: int, feature: str, **changes: Any) -> dict[str, Any]:
        async with self._lock:
            enabled, config = await self.get(user_id, chat_id, feature)
            config = {**config, **changes}
            await self._write(user_id, chat_id, feature, enabled, config)
        return config

    async def enabled_chats(self, user_id: int, feature: str | None = None) -> list[tuple[int, str]]:
        async with self.db.session() as s:
            rows = await ChatSettingsRepo(s).enabled_for_user(user_id, feature)
        return [(row.chat_id, row.feature) for row in rows]

    async def enabled_everywhere(self, feature: str) -> list[tuple[int, int, dict[str, Any]]]:
        """(user_id, chat_id, configuration) of every chat where `feature` is on, for background jobs."""
        async with self.db.session() as s:
            rows = await ChatSettingsRepo(s).enabled_with_feature(feature)
        return [(row.user_id, row.chat_id, dict(row.configuration or {})) for row in rows]

    async def disable_all(self, user_id: int) -> int:
        async with self._lock:
            async with self.db.session() as s:
                count = await ChatSettingsRepo(s).disable_all(user_id)
            self.forget_user(user_id)
        return count

    def forget_user(self, user_id: int) -> None:
        self._writes += 1
        for key in [k for k in self._cache if k[0] == user_id]:
            del self._cache[key]
