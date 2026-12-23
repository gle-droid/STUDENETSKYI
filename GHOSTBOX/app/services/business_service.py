"""Telegram Business connections: state, rights and the per-user list of allowed chats.

A connection is created by Telegram (update `business_connection`) when the account owner
adds the bot in Telegram → Settings → Telegram Business → Chatbots. Only that owner's
outgoing messages may trigger commands; everything is keyed by the connection id that
Telegram puts on every business update, so one user's connection can never act on
another user's data.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, replace
from functools import partial
from typing import Any

from aiogram import Bot
from aiogram.types import BusinessConnection as TgBusinessConnection
from aiogram.types import Chat as TgChat

from app.database.database import Database
from app.database.models import BusinessConnection, Chat, utcnow
from app.database.repositories import ChatRepo, ChatSettingsRepo, ConnectionRepo, MessageRepo, UserRepo
from app.integrations.telegram import SEND_ERRORS, call_with_retry
from app.services.chat_modes import usable
from app.services.settings_service import SettingsService
from app.utils.cached_reads import CachedReads
from app.utils.locks import KeyedLock
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

RIGHT_KEYS = (
    "can_reply",
    "can_read_messages",
    "can_delete_sent_messages",
    "can_delete_all_messages",
    "can_edit_name",
    "can_edit_bio",
    "can_edit_profile_photo",
    "can_edit_username",
    "can_change_gift_settings",
    "can_view_gifts_and_stars",
    "can_convert_gifts_to_stars",
    "can_transfer_and_upgrade_gifts",
    "can_transfer_stars",
    "can_manage_stories",
)
# Rights GHOSTBOX actually uses (shown first in the status screen).
USED_RIGHTS = ("can_reply", "can_delete_all_messages", "can_delete_sent_messages", "can_read_messages")


def rights_from_telegram(connection: TgBusinessConnection) -> dict[str, bool]:
    rights: dict[str, bool] = {key: False for key in RIGHT_KEYS}
    if connection.rights is not None:
        for key in RIGHT_KEYS:
            rights[key] = bool(getattr(connection.rights, key, False))
    elif connection.can_reply is not None:  # pre-9.0 field, still sent by some servers
        rights["can_reply"] = bool(connection.can_reply)
    return rights


@dataclass(frozen=True)
class ConnectionInfo:
    connection_id: str
    user_id: int  # internal GHOSTBOX user id
    owner_telegram_id: int
    user_chat_id: int
    is_enabled: bool
    rights: dict[str, bool]

    def can(self, right: str) -> bool:
        return bool(self.rights.get(right))

    @classmethod
    def from_model(cls, row: BusinessConnection, owner_telegram_id: int) -> ConnectionInfo:
        return cls(
            connection_id=row.connection_id,
            user_id=row.user_id,
            owner_telegram_id=owner_telegram_id,
            user_chat_id=row.user_chat_id,
            is_enabled=row.is_enabled,
            rights={k: bool(v) for k, v in row.permissions.items()},
        )


@dataclass(frozen=True)
class ConnectionChange:
    info: ConnectionInfo
    created: bool
    enabled_changed: bool
    added_rights: list[str]
    removed_rights: list[str]


@dataclass(frozen=True)
class ChatState:
    chat_id: int
    title: str
    is_allowed: bool
    created: bool


def chat_title(chat: TgChat) -> str:
    name = chat.title or " ".join(p for p in (chat.first_name, chat.last_name) if p)
    return name or (f"@{chat.username}" if chat.username else str(chat.id))


@dataclass(frozen=True)
class _SeenChat:
    state: ChatState
    details: tuple[object, ...]  # what Telegram said about the chat: a change is saved at once
    saved_at: float  # monotonic


class BusinessService:
    CACHE_TTL = 300.0
    TOUCH_INTERVAL = 60.0  # "last message" of a busy chat is written once a minute, not with every message

    def __init__(self, db: Database, bot: Bot, settings: SettingsService) -> None:
        self.db = db
        self.bot = bot
        self.settings = settings
        self._connections: CachedReads[str, ConnectionInfo] = CachedReads(self._read_or_ask, limit=20_000, seconds=self.CACHE_TTL)
        self.owner_ok_until: RecentDict[int, float] = RecentDict(20_000)  # user_id -> monotonic time: owner checks passed (fast mute path)
        self._chats: RecentDict[tuple[int, int], _SeenChat] = RecentDict(50_000)
        self._chat_changes = 0  # a write that overlapped a change of the chat's state must not bring the old state back
        self._touching = KeyedLock()
        self._allowed: CachedReads[tuple[int, int], bool] = CachedReads(self._read_allowed, limit=50_000)

    # ------------------------------------------------------------------ connections
    async def apply_update(self, connection: TgBusinessConnection) -> ConnectionChange:
        """Store a business_connection update and describe what changed."""
        rights = rights_from_telegram(connection)
        async with self.db.session() as s:
            user, _ = await UserRepo(s).upsert(
                telegram_id=connection.user.id,
                username=connection.user.username,
                first_name=connection.user.first_name,
                last_name=connection.user.last_name,
                language_code=connection.user.language_code,
            )
            row, previous = await ConnectionRepo(s).upsert(
                connection_id=connection.id,
                user_id=user.id,
                user_chat_id=connection.user_chat_id,
                is_enabled=connection.is_enabled,
                permissions=rights,
                connected_at=connection.date,
            )
            info = ConnectionInfo.from_model(row, user.telegram_id)
        self._connections.forget(info.connection_id)
        old_rights: dict[str, Any] = previous.permissions if previous else {}
        added = [k for k in RIGHT_KEYS if rights.get(k) and not old_rights.get(k)] if previous else []
        removed = [k for k in RIGHT_KEYS if old_rights.get(k) and not rights.get(k)] if previous else []
        return ConnectionChange(
            info=info,
            created=previous is None,
            enabled_changed=previous is not None and previous.is_enabled != info.is_enabled,
            added_rights=added,
            removed_rights=removed,
        )

    async def get(self, connection_id: str) -> ConnectionInfo | None:
        return await self._connections.get(connection_id)

    async def _read_or_ask(self, connection_id: str) -> ConnectionInfo | None:
        """From the database, or from Telegram when the bot has not seen this connection yet (e.g. a new database)."""
        async with self.db.session() as s:
            row = await ConnectionRepo(s).get(connection_id)
            if row is not None and row.permissions:  # every right has its value there: none at all means a damaged row
                owner = await UserRepo(s).get(row.user_id)
                return ConnectionInfo.from_model(row, owner.telegram_id if owner else row.user_chat_id)
        return await self.refresh(connection_id)

    async def refresh(self, connection_id: str) -> ConnectionInfo | None:
        """Ask Telegram for the current state of a connection (getBusinessConnection)."""
        try:
            connection = await call_with_retry(
                partial(self.bot.get_business_connection, business_connection_id=connection_id), limiter=None
            )
        except SEND_ERRORS as exc:
            logger.info("getBusinessConnection(%s) failed: %s", connection_id, exc)
            return None
        change = await self.apply_update(connection)
        return change.info

    async def active_for_user(self, user_id: int) -> ConnectionInfo | None:
        async with self.db.session() as s:
            row = await ConnectionRepo(s).active_for_user(user_id)
            if row is None:
                return None
            owner = await UserRepo(s).get(user_id)
            return ConnectionInfo.from_model(row, owner.telegram_id if owner else row.user_chat_id)

    async def latest_for_user(self, user_id: int) -> BusinessConnection | None:
        async with self.db.session() as s:
            return await ConnectionRepo(s).latest_for_user(user_id)

    def _forget_chats(self, user_id: int) -> None:
        self._chat_changes += 1
        for key in [k for k in self._chats if k[0] == user_id]:
            del self._chats[key]
        self._allowed.forget_where(lambda key, _: key[0] == user_id)

    def forget_user(self, user_id: int) -> None:
        self._connections.forget_where(lambda _, info: info is None or info.user_id == user_id)
        self.owner_ok_until.pop(user_id, None)
        self._forget_chats(user_id)

    # ------------------------------------------------------------------ chats
    async def touch_chat(self, info: ConnectionInfo, chat: TgChat) -> ChatState:
        """Note that a chat is in use. Its state comes from memory when nothing changed since the last write."""
        key = (info.user_id, chat.id)
        details = (chat_title(chat), chat.username, info.connection_id)

        def seen() -> ChatState | None:
            last = self._chats.get(key)
            fresh = last is not None and last.details == details and time.monotonic() - last.saved_at < self.TOUCH_INTERVAL
            return last.state if last is not None and fresh else None

        if (known := seen()) is not None:
            return known
        async with self._touching.of(key):  # messages of one chat that came together write it down once
            if (known := seen()) is not None:
                return known
            changes = self._chat_changes
            state = await self._save_chat(info, chat)
            if changes == self._chat_changes:
                self._chats[key] = _SeenChat(replace(state, created=False), details, time.monotonic())
            return state

    async def _save_chat(self, info: ConnectionInfo, chat: TgChat) -> ChatState:
        prefs = await self.settings.prefs(info.user_id)
        default_allowed = prefs.get("business.chat_mode") == "all"
        async with self.db.session() as s:
            row, created = await ChatRepo(s).touch(
                user_id=info.user_id,
                chat_id=chat.id,
                title=chat_title(chat),
                username=chat.username,
                chat_type=str(chat.type),
                business_connection_id=info.connection_id,
                default_allowed=default_allowed,
                seen_at=utcnow(),
            )
            return ChatState(row.chat_id, row.chat_title or str(row.chat_id), row.is_allowed, created)

    async def _read_allowed(self, key: tuple[int, int]) -> bool | None:
        async with self.db.session() as s:
            row = await ChatRepo(s).get(*key)
        return row.is_allowed if row is not None else None

    async def is_chat_allowed(self, user_id: int, chat_id: int) -> bool:
        allowed = await self._allowed.get((user_id, chat_id))
        if allowed is None:  # a chat nobody has written in yet
            return (await self.settings.prefs(user_id)).get("business.chat_mode") == "all"
        return allowed

    async def set_chat_allowed(self, user_id: int, chat_id: int, allowed: bool) -> bool:
        async with self.db.session() as s:
            known = await ChatRepo(s).set_allowed(user_id, chat_id, allowed)
        self._forget_chats(user_id)
        return known

    async def set_chat_mode(self, user_id: int, mode: str) -> None:
        await self.settings.set(user_id, "business.chat_mode", mode)
        async with self.db.session() as s:
            await ChatRepo(s).set_all_allowed(user_id, mode == "all")
        self._forget_chats(user_id)

    async def get_chat(self, user_id: int, chat_id: int) -> Chat | None:
        async with self.db.session() as s:
            return await ChatRepo(s).get(user_id, chat_id)

    async def list_chats(self, user_id: int, page: int, per_page: int = 8) -> tuple[list[Chat], int]:
        async with self.db.session() as s:
            repo = ChatRepo(s)
            total = await repo.count(user_id)
            rows = list(await repo.list(user_id, offset=page * per_page, limit=per_page))
        return rows, total

    async def chat_overview(self, user_id: int, chat_id: int) -> tuple[Chat | None, int, dict[str, dict[str, Any]]]:
        """The chat, how many of its messages are stored, and the modes that are on there with their configuration."""
        async with self.db.session() as s:
            chat = await ChatRepo(s).get(user_id, chat_id)
            count = await MessageRepo(s).count(user_id, chat_id)
            rows = await ChatSettingsRepo(s).for_chat(user_id, chat_id)
            modes = {row.feature: usable(row.configuration) for row in rows if row.is_enabled}
        return chat, count, modes
