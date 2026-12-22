"""Typed user settings stored as key/value rows in `user_settings`.

Defaults live here (not in the database), so new settings can be added without a
migration. Values are validated before they are written.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.database.database import Database
from app.database.repositories import SettingsRepo
from app.utils.validators import is_valid_timezone

SUPPORTED_LANGUAGES = ("ru", "en")
CHAT_MODES = ("all", "whitelist")
SOKRAT_STYLES_RANDOM = "random"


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


def _style(value: Any) -> str:
    if not isinstance(value, str) or not (value == SOKRAT_STYLES_RANDOM or value.isidentifier()):
        raise ValueError("invalid style")
    return value


@dataclass(frozen=True)
class SettingDef:
    default: Any
    validate: Callable[[Any], Any]


def build_schema(config: Settings) -> dict[str, SettingDef]:
    return {
        "lang": SettingDef(None, _choice(*SUPPORTED_LANGUAGES)),
        "timezone": SettingDef(config.default_timezone, _timezone),
        "notifications": SettingDef(True, _bool),
        # Storage of business messages (needed by .antidelete and .antichat)
        "storage.enabled": SettingDef(False, _bool),
        "storage.media": SettingDef(True, _bool),
        "storage.retention_days": SettingDef(config.message_retention_days, _int_range(1, 365)),
        "antidelete.enabled": SettingDef(False, _bool),
        "antidelete.edits": SettingDef(True, _bool),
        "antidelete.own": SettingDef(False, _bool),
        # Business chats
        "business.chat_mode": SettingDef("all", _choice(*CHAT_MODES)),
        "business.delete_commands": SettingDef(True, _bool),
        # Features
        "ai.profanity": SettingDef(True, _bool),
        "sokrat.style": SettingDef(SOKRAT_STYLES_RANDOM, _style),
        "bull.min": SettingDef(2, _int_range(1, 6)),
        "bull.max": SettingDef(4, _int_range(1, 6)),
        "bull.custom": SettingDef([], _str_list(100, 300)),
        "sound.custom": SettingDef([], _str_list(30, 300)),  # "name\tfile_id" for .sound
        "spam.interval": SettingDef(config.spam_default_interval, _float_range(config.spam_min_interval, 60.0)),
        "print.minutes": SettingDef(config.print_default_minutes, _int_range(1, config.print_max_minutes)),
        "commands.disabled": SettingDef([], _str_list(100, 32)),
        "pro.until": SettingDef(0, _int_range(0, 2**40)),  # GHOSTBOX Pro expiry, unix time
        "pro.trial_used": SettingDef(False, _bool),
        "pro.reminded_soon": SettingDef(0, _int_range(0, 2**40)),  # expiry we already warned about a day ahead
        "pro.reminded_end": SettingDef(0, _int_range(0, 2**40)),  # expiry we already said "it ended" about
        "ref.by": SettingDef(0, _int_range(0, 2**40)),  # who invited this user (GHOSTBOX id)
        "ref.rewarded": SettingDef(False, _bool),
        "ref.count": SettingDef(0, _int_range(0, 2**31)),  # people this user invited
        "ref.days": SettingDef(0, _int_range(0, 2**31)),  # Pro days earned by invites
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

    def as_dict(self) -> dict[str, Any]:
        return {key: self.get(key) for key in self._schema}


class SettingsService:
    def __init__(self, db: Database, config: Settings) -> None:
        self.db = db
        self.config = config
        self.schema = build_schema(config)
        self._cache: dict[int, dict[str, Any]] = {}
        self._writes = 0  # a read that overlapped a write must not put the old value into the cache

    async def prefs(self, user_id: int) -> Prefs:
        values = self._cache.get(user_id)
        if values is None:
            writes = self._writes
            async with self.db.session() as s:
                stored = await SettingsRepo(s).all(user_id)
            values = {}
            for key, value in stored.items():
                definition = self.schema.get(key)
                if definition is None:
                    continue  # setting removed from the schema
                try:
                    values[key] = definition.validate(value)
                except ValueError:
                    continue  # corrupted value: fall back to default
            if writes == self._writes:
                self._cache[user_id] = values
        return Prefs(dict(values), self.schema)

    async def set(self, user_id: int, key: str, value: Any) -> Any:
        definition = self.schema.get(key)
        if definition is None:
            raise KeyError(key)
        clean = definition.validate(value)
        async with self.db.session() as s:
            await SettingsRepo(s).set(user_id, key, clean)
        self.forget(user_id)
        return clean

    async def toggle(self, user_id: int, key: str) -> bool:
        prefs = await self.prefs(user_id)
        new_value = not bool(prefs.get(key))
        await self.set(user_id, key, new_value)
        return new_value

    async def reset(
        self,
        user_id: int,
        keep: tuple[str, ...] = (
            "lang",
            "timezone",
            "pro.until",
            "pro.trial_used",
            "pro.reminded_soon",
            "pro.reminded_end",
            "ref.by",
            "ref.rewarded",
            "ref.count",
            "ref.days",
        ),
    ) -> None:
        prefs = await self.prefs(user_id)
        kept = {k: prefs.get(k) for k in keep if not prefs.is_default(k)}
        async with self.db.session() as s:
            repo = SettingsRepo(s)
            await repo.delete_all(user_id)
            for key, value in kept.items():
                await repo.set(user_id, key, value)
        self.forget(user_id)

    def forget(self, user_id: int) -> None:
        self._writes += 1
        self._cache.pop(user_id, None)

    def resolve_language(self, prefs: Prefs, telegram_language: str | None) -> str:
        lang = prefs.get("lang")
        if lang in SUPPORTED_LANGUAGES:
            return str(lang)
        if telegram_language and telegram_language.split("-")[0] == "en" and self.config.default_language != "en":
            return "en"
        return self.config.default_language
