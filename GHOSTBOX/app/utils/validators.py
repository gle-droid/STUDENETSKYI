"""Validation of user input: durations, usernames, model names, time zones, numbers."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

_DURATION_RE = re.compile(r"^(\d{1,4})\s*([a-zа-яё]+)$", re.IGNORECASE)
_UNITS: dict[str, int] = {}
for _names, _seconds in (
    (("m", "min", "mins", "minute", "minutes", "м", "мин", "минут", "минута", "минуты"), 60),
    (("h", "hr", "hour", "hours", "ч", "час", "часа", "часов"), 3600),
    (("d", "day", "days", "д", "дн", "день", "дня", "дней"), 86400),
    (("w", "week", "weeks", "н", "нед", "неделя", "недели", "недель"), 7 * 86400),
):
    for _name in _names:
        _UNITS[_name] = _seconds

FOREVER_WORDS = {"forever", "perm", "permanent", "навсегда", "всегда", "0"}

MIN_RESTRICT_SECONDS = 60
# Telegram treats restrictions longer than 366 days as permanent.
MAX_RESTRICT_SECONDS = 366 * 86400


@dataclass(frozen=True)
class Duration:
    seconds: int | None  # None = forever

    @property
    def forever(self) -> bool:
        return self.seconds is None


class DurationError(ValueError):
    pass


def parse_duration(raw: str) -> Duration:
    """Parse '1h', '30m', '7d', '2w', '6ч', 'forever'."""
    value = raw.strip().lower()
    if value in FOREVER_WORDS:
        return Duration(None)
    match = _DURATION_RE.match(value)
    if not match:
        raise DurationError(raw)
    amount, unit = int(match.group(1)), match.group(2)
    if unit not in _UNITS or amount <= 0:
        raise DurationError(raw)
    seconds = amount * _UNITS[unit]
    if seconds < MIN_RESTRICT_SECONDS:
        raise DurationError(raw)
    if seconds > MAX_RESTRICT_SECONDS:
        return Duration(None)
    return Duration(seconds)


def format_duration(duration: Duration, lang: str) -> str:
    if duration.seconds is None:
        return "навсегда" if lang == "ru" else "forever"
    seconds = duration.seconds
    parts: list[str] = []
    for unit_seconds, ru, en in ((86400, "д", "d"), (3600, "ч", "h"), (60, "мин", "min")):
        if seconds >= unit_seconds:
            count, seconds = divmod(seconds, unit_seconds)
            parts.append(f"{count} {ru if lang == 'ru' else en}")
    return " ".join(parts) or ("1 мин" if lang == "ru" else "1 min")


_USERNAME_RE = re.compile(r"^@?([A-Za-z][A-Za-z0-9_]{3,31})$")


def parse_username(raw: str) -> str | None:
    match = _USERNAME_RE.match(raw.strip())
    return match.group(1).lower() if match else None


def parse_user_id(raw: str) -> int | None:
    value = raw.strip()
    if re.fullmatch(r"\d{4,16}", value):
        return int(value)
    return None


_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}$")


def is_valid_model_name(name: str) -> bool:
    return bool(_MODEL_RE.match(name.strip()))


def is_valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name.strip())
    except (ZoneInfoNotFoundError, ValueError, OSError):  # OSError: a folder like "Europe", or a name longer than a file name may be
        return False
    return True


@lru_cache(maxsize=1)
def _timezone_names() -> dict[str, str]:
    """Lower-case full names ("europe/kyiv") and city names ("kyiv") of all known time zones."""
    names = sorted(available_timezones())
    found = {name.lower(): name for name in names}
    for name in names:
        found.setdefault(name.rsplit("/", 1)[-1].lower(), name)
    return found


def find_timezone(text: str) -> str | None:
    """The official name of a time zone written as "Europe/Kyiv", "europe/kyiv", "Kyiv" or "New York"."""
    value = text.strip()
    if is_valid_timezone(value):
        return value
    return _timezone_names().get(value.lower().replace(" ", "_"))


def parse_int(raw: str, minimum: int, maximum: int) -> int | None:
    value = raw.strip()
    if not re.fullmatch(r"[+-]?\d{1,9}", value):
        return None
    number = int(value)
    if number < minimum or number > maximum:
        return None
    return number


def parse_float(raw: str, minimum: float, maximum: float) -> float | None:
    value = raw.strip().replace(",", ".")
    if not re.fullmatch(r"\d{1,4}(\.\d{1,3})?", value):
        return None
    number = float(value)
    if number < minimum or number > maximum:
        return None
    return number
