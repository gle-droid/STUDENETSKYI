"""Small helpers for handlers."""

from __future__ import annotations

import html
import re

from aiogram.types import CallbackQuery, Message

_TAG_RE = re.compile(r"<[^>]+>")
ALERT_LIMIT = 200  # Telegram limit for callback answer text


def menu_message(callback: CallbackQuery) -> Message | None:
    """The message a button belongs to, if it can still be edited."""
    return callback.message if isinstance(callback.message, Message) else None


def plain(text: str, limit: int = ALERT_LIMIT) -> str:
    """Callback notifications are plain text: drop HTML tags, decode entities, fit the limit."""
    value = html.unescape(_TAG_RE.sub("", text)).strip()
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


async def answer(callback: CallbackQuery, text: str | None = None, show_alert: bool = False) -> None:
    await callback.answer(plain(text) if text else None, show_alert=show_alert)
