"""Typed user settings stored as key/value rows in `user_settings`.

Defaults live here (not in the database), so new settings can be added without a
migration. Values are validated before they are written.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app import i18n
from app.config import Settings
from app.database.database import Database
from app.database.repositories import SettingsRepo
from app.utils.cached_reads import CachedReads
from app.utils.locks import KeyedLock
from app.utils.validators import is_valid_timezone

AlsoSave = Callable[[AsyncSession], Awaitable[None]]  # writes something more in the same transaction

SUPPORTED_LANGUAGES = ("ru", "en")
CHAT_MODES = ("all", "whitelist")


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError("expected boolean")


def _int_range(lo: int, hi: int) -> Callable[[Any], int]:
    def check(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
            raise ValueError(f"expected integer {lo}..{hi}")
        return value

    return check


def _float_range(lo: float, hi: float) -> Callable[[Any], float]:
    def check(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= float(value) <= hi:
            raise ValueError(f"expected number {lo}..{hi}")
        return float(value)

    return check


def _choice(*options: str) -> Callable[[Any], str]:
    def check(value: Any) -> str:
        if value not in options:
            raise ValueError(f"expected one of {options}")
        return str(value)

    return check


def _timezone(value: Any) -> str:
    if not isinstance(value, str) or not is_valid_timezone(value):
        raise ValueError("unknown time zone")
    return value.strip()


def _str_list(max_items: int, max_len: int) -> Callable[[Any], list[str]]:
    def check(value: Any) -> list[str]:
        if not isinstance(value, list) or len(value) > max_items:
            raise ValueError("expected list")
        result = []
        for item in value:
            if not isinstance(item, str) or not item.strip() or len(item) > max_len:
                raise ValueError("invalid list item")
            result.append(item.strip())
        return result

    return check


def _start_payload(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 64 or not all(c.isalnum() or c in "_-" for c in value):
        raise ValueError("invalid start payload")
    return value


def _afk(value: Any) -> dict[str, Any]:
    """{} or {"since": …, "until": 0 or when it ends, "reason": …, "chats": {chat id: [name, messages, has had the answer]}}"""
    if value == {}:
        return {}
    if not isinstance(value, dict) or not isinstance(value.get("reason"), str) or not isinstance(value.get("chats"), dict):
        raise ValueError("invalid away state")
    times = {key: _int_range(0, 2**37)(value.get(key)) for key in ("since", "until")}
    for person in value["chats"].values():
        if not isinstance(person, list) or [type(part) for part in person] != [str, int, bool]:
            raise ValueError("invalid person in the away state")
    return {**times, "reason": value["reason"], "chats": value["chats"]}


def _auto(value: Any) -> dict[str, Any]:
    """{"on": …, "rules": [["word, another", answer], …]}"""
    if not isinstance(value, dict) or not isinstance(value.get("on"), bool) or not isinstance(value.get("rules"), list):
        raise ValueError("invalid answers to words")
    for rule in value["rules"]:
        if not isinstance(rule, list) or [type(part) for part in rule] != [str, str]:
            raise ValueError("invalid answer to a word")
    return {"on": value["on"], "rules": value["rules"]}


MAX_USED_CODES = 1000
MAX_CATCH_CHATS = 1000


@dataclass(frozen=True)
class SettingDef:
    default: Any
    validate: Callable[[Any], Any]


def build_schema(config: Settings) -> dict[str, SettingDef]:
    return {
        "lang": SettingDef(None, _choice(*SUPPORTED_LANGUAGES)),
        "timezone": SettingDef(config.default_timezone, _timezone),
        "notifications": SettingDef(True, _bool),
        "ui.simple": SettingDef(False, _bool),  # /simple: the ordinary menu, for apps that cannot show rich messages
        "ui.simple_offered": SettingDef(False, _bool),  # the person has been told about /simple
        # Storage of business messages (needed by .antidelete and .antichat)
        "storage.enabled": SettingDef(False, _bool),
        "storage.media": SettingDef(True, _bool),
        "storage.retention_days": SettingDef(config.message_retention_days, _int_range(1, 365)),
        "antidelete.enabled": SettingDef(False, _bool),  # in every chat
        "antidelete.chats": SettingDef([], _str_list(MAX_CATCH_CHATS, 20)),  # or only in these, while it is not on everywhere
        "antidelete.edits": SettingDef(True, _bool),
        "antidelete.own": SettingDef(False, _bool),
        "antidelete.caught": SettingDef(0, _int_range(0, 2**31)),  # deleted messages of other people sent to the owner
        # Business chats
        "business.chat_mode": SettingDef("all", _choice(*CHAT_MODES)),
        "business.delete_commands": SettingDef(True, _bool),
        # Features
        "ai.profanity": SettingDef(True, _bool),
        "bull.min": SettingDef(2, _int_range(1, 6)),
        "bull.max": SettingDef(4, _int_range(1, 6)),
        "bull.custom": SettingDef([], _str_list(100, 300)),
        "sound.custom": SettingDef([], _str_list(30, 300)),  # "name\tfile_id" for .sound
        "spam.interval": SettingDef(config.spam_default_interval, _float_range(config.spam_min_interval, 60.0)),
        "print.minutes": SettingDef(config.print_default_minutes, _int_range(1, config.print_max_minutes)),
        "commands.disabled": SettingDef([], _str_list(100, 32)),
        "auto": SettingDef({"on": False, "rules": []}, _auto),  # the answers to words of `.auto`
        "afk": SettingDef({}, _afk),  # the owner is away: since when, until when, why, and who has written
        "pro.until": SettingDef(0, _int_range(0, 2**40)),  # GHOSTBOX Pro expiry, unix time
        "pro.trial_used": SettingDef(False, _bool),
        "pro.reminded_soon": SettingDef(0, _int_range(0, 2**40)),  # expiry we already warned about a day ahead
        "pro.reminded_end": SettingDef(0, _int_range(0, 2**40)),  # expiry we already said "it ended" about
        "promo.told": SettingDef("", _start_payload),  # the last day of the promotion this user was told about
        "promo.last_call": SettingDef("", _start_payload),  # the same, for the last call the day before it ends
        "promo.invited": SettingDef("", _start_payload),  # the day this user was asked to connect the bot
        "promo.off": SettingDef(False, _bool),  # no news about promotions
        "ref.by": SettingDef(0, _int_range(0, 2**40)),  # who invited this user (GHOSTBOX id)
        "ref.rewarded": SettingDef(False, _bool),
        "ref.count": SettingDef(0, _int_range(0, 2**31)),  # people this user invited
        "ref.days": SettingDef(0, _int_range(0, 2**31)),  # Pro days earned by invites
        "code.used": SettingDef([], _str_list(MAX_USED_CODES, 32)),  # promo codes this user has had
        "recap.weekly": SettingDef(True, _bool),  # on Sunday evening the owner gets the card of the busiest chat
        "recap.told": SettingDef("", _start_payload),  # the last Sunday it was sent
        "start.pending": SettingDef("", _start_payload),  # a /start link opened before subscribing
    }


class Prefs:
    """Read-only view of a user's settings with defaults applied."""

    def __init__(self, values: dict[str, Any], schema: dict[str, SettingDef]) -> None:
        self._values = values
        self._schema = schema

    def get(self, key: str) -> Any:
        if key in self._values:
            return self._values[key]
        return self._schema[key].default

    def __getitem__(self, key: str) -> Any:
        return self.get(key)

    def is_default(self, key: str) -> bool:
        return key not in self._values

    def feature_on(self, feature: str) -> bool:
        """False: the user switched the whole feature off in Settings → Functions."""
        return feature not in (self.get("commands.disabled") or [])

    @property
    def antidelete_on(self) -> bool:
        """Deleted messages are caught in every chat."""
        return bool(self.get("antidelete.enabled")) and self.feature_on("antidelete")

    @property
    def antidelete_any(self) -> bool:
        """They are caught at least in one chat."""
        return self.antidelete_on or (bool(self.get("antidelete.chats")) and self.feature_on("antidelete"))

    def antidelete_in(self, chat_id: int) -> bool:
        return self.antidelete_on or (str(chat_id) in self.get("antidelete.chats") and self.feature_on("antidelete"))

    def keeps_in(self, chat_id: int) -> bool:
        """Messages are only saved for an archive or for the notices about deleted ones."""
        return bool(self.get("storage.enabled")) or self.antidelete_in(chat_id)


class SettingsService:
    def __init__(self, db: Database, config: Settings) -> None:
        self.db = db
        self.config = config
        self.schema = build_schema(config)
        self._values: CachedReads[int, dict[str, Any]] = CachedReads(self._read, limit=20_000)
        self._changes = KeyedLock()

    async def _read(self, user_id: int) -> dict[str, Any]:
        async with self.db.session() as s:
            stored = await SettingsRepo(s).all(user_id)
        values: dict[str, Any] = {}
        for key, value in stored.items():
            definition = self.schema.get(key)
            if definition is None:
                continue  # setting removed from the schema
            try:
                values[key] = definition.validate(value)
            except ValueError:
                continue  # corrupted value: fall back to default
        return values

    async def prefs(self, user_id: int) -> Prefs:
        return Prefs(dict(await self._values.get(user_id) or {}), self.schema)

    async def of_everyone(self, key: str) -> dict[int, Any]:
        """One setting of all the people who changed it: for the periodic jobs, in one query."""
        async with self.db.session() as s:
            stored = await SettingsRepo(s).of_everyone(key)
        values: dict[int, Any] = {}
        for user_id, value in stored.items():
            with suppress(ValueError):  # a damaged value counts as not set
                values[user_id] = self.schema[key].validate(value)
        return values

    async def set(self, user_id: int, key: str, value: Any) -> Any:
        return (await self.set_many(user_id, {key: value}))[key]

    async def set_many(self, user_id: int, values: Mapping[str, Any], also: AlsoSave | None = None) -> dict[str, Any]:
        """Save settings that belong together (and what `also` writes): all of it or, if the database fails half way, nothing."""
        clean = {key: self.schema[key].validate(value) for key, value in values.items()}
        async with self.db.session() as s:
            for key, value in clean.items():
                await SettingsRepo(s).set(user_id, key, value)
            if also is not None:
                await also(s)
        self.forget(user_id)
        return clean

    async def change(self, user_id: int, key: str, change: Callable[[Any], Any]) -> Any:
        """Save `change(current value)`. Changes made at the same moment run one after another, so none is lost."""
        async with self._changes.of(user_id):
            return await self.set(user_id, key, change((await self.prefs(user_id)).get(key)))

    async def toggle(self, user_id: int, key: str) -> bool:
        return await self.change(user_id, key, lambda value: not bool(value))

    async def reset(
        self,
        user_id: int,
        keep: tuple[str, ...] = (
            "lang",
            "timezone",
            "ui.simple",
            "ui.simple_offered",
            "pro.until",
            "pro.trial_used",
            "pro.reminded_soon",
            "pro.reminded_end",
            "antidelete.caught",
            "promo.told",
            "promo.last_call",
            "promo.invited",
            "promo.off",
            "ref.by",
            "ref.rewarded",
            "ref.count",
            "ref.days",
            "code.used",
            "recap.told",
            "bull.custom",
            "sound.custom",
            "auto",
        ),
    ) -> None:
        async with self.db.session() as s:
            await SettingsRepo(s).delete_except(user_id, keep)
        self.forget(user_id)

    def forget(self, user_id: int) -> None:
        self._values.forget(user_id)

    def resolve_language(self, prefs: Prefs, telegram_language: str | None) -> str:
        lang = prefs.get("lang")
        if lang in SUPPORTED_LANGUAGES:
            return str(lang)
        return i18n.telegram_language(telegram_language, self.config.default_language)
