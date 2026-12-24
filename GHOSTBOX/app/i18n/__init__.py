"""Minimal i18n: `t(lang, key, **params)` with Russian as the reference language."""

from __future__ import annotations

import logging
from typing import Any

from app.i18n.en import STRINGS as EN
from app.i18n.ru import STRINGS as RU

logger = logging.getLogger(__name__)

LANGUAGES: dict[str, dict[str, str]] = {"ru": RU, "en": EN}
LANGUAGE_NAMES = {"ru": "Русский", "en": "English"}


class _SafeDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def t(lang: str, key: str, /, **params: Any) -> str:
    table = LANGUAGES.get(lang, RU)
    template = table.get(key)
    if template is None:
        template = RU.get(key)
        if template is None:
            logger.error("missing i18n key %s", key)
            return key
    if not params:
        return template
    return template.format_map(_SafeDict(params))


def number(lang: str, n: int) -> str:
    """12 345 in Russian (the space does not break the line), 12,345 in English."""
    return f"{n:,}" if lang == "en" else f"{n:,}".replace(",", "\N{NO-BREAK SPACE}")


def count(lang: str, unit: str, n: int) -> str:
    """ "1 день", "2 дня", "5 дней". All forms are in one string: "день|дня|дней", in English "day|days"."""
    forms = t(lang, f"n.{unit}").split("|")
    if lang == "en":
        form = 0 if n == 1 else 1
    else:
        form = 0 if n % 10 == 1 and n % 100 != 11 else 1 if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else 2
    return f"{number(lang, n)} {forms[form]}"


def telegram_language(code: str | None, default: str) -> str:
    """The language for someone who has not chosen one: English for an English Telegram, otherwise the bot's own."""
    return "en" if code and code.split("-")[0] == "en" else default


def has_key(lang: str, key: str) -> bool:
    return key in LANGUAGES.get(lang, RU)
