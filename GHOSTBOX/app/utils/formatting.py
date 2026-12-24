"""Text helpers: HTML escaping, splitting long texts, human-readable sizes and dates."""

from __future__ import annotations

import html
import re
from datetime import datetime
from zoneinfo import ZoneInfo

TELEGRAM_TEXT_LIMIT = 4096
TELEGRAM_CAPTION_LIMIT = 1024


def h(value: object) -> str:
    """Escape a value for Telegram HTML parse mode."""
    return html.escape("" if value is None else str(value), quote=False)


def one_line(value: object) -> str:
    """A name or a title typed by somebody, for one line of a menu text: line breaks and tabs mean something there."""
    return h(" ".join(str(value).split()))


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - len(suffix))].rstrip() + suffix


_SENTENCE_END = re.compile(r"(?<=[.!?…»\"])\s+")


def trim_to_sentence(text: str, limit: int) -> tuple[str, bool]:
    """Trim text to `limit` characters, preferring a sentence boundary.

    Returns (text, was_trimmed).
    """
    text = text.strip()
    if len(text) <= limit:
        return text, False
    window = text[:limit]
    boundaries = [m.start() for m in _SENTENCE_END.finditer(window)]
    cut = boundaries[-1] if boundaries and boundaries[-1] > limit * 0.5 else -1
    if cut > 0:
        return window[:cut].rstrip(), True
    space = window.rfind(" ")
    if space > limit * 0.5:
        return window[:space].rstrip() + "…", True
    return window.rstrip() + "…", True


def split_text(text: str, limit: int = TELEGRAM_TEXT_LIMIT) -> list[str]:
    """Split text into chunks no longer than `limit`, preferring paragraph/sentence/word boundaries."""
    text = text.strip()
    if not text:
        return []
    chunks: list[str] = []
    while len(text) > limit:
        window = text[:limit]
        cut = window.rfind("\n\n")
        if cut < limit * 0.4:
            cut = window.rfind("\n")
        if cut < limit * 0.4:
            matches = [m.end() for m in _SENTENCE_END.finditer(window)]
            cut = matches[-1] if matches and matches[-1] > limit * 0.4 else -1
        if cut < limit * 0.4:
            cut = window.rfind(" ")
        if cut <= 0:
            cut = limit
        chunks.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        chunks.append(text)
    return chunks


def human_size(num_bytes: int, lang: str) -> str:
    units = ("B", "KB", "MB", "GB") if lang == "en" else ("Б", "КБ", "МБ", "ГБ")
    size, step = float(num_bytes), 0
    while size >= 1024 and step < len(units) - 1:
        size, step = size / 1024, step + 1
    return f"{size:.0f} {units[step]}" if step == 0 or size >= 100 else f"{size:.1f} {units[step]}"


def to_local(dt: datetime, tz_name: str) -> datetime:
    try:
        return dt.astimezone(ZoneInfo(tz_name))
    except Exception:
        return dt


def fmt_datetime(dt: datetime, tz_name: str) -> str:
    return to_local(dt, tz_name).strftime("%d.%m.%Y %H:%M")


def display_name(first_name: str | None, last_name: str | None = None, username: str | None = None) -> str:
    name = " ".join(part for part in (first_name, last_name) if part).strip()
    if name:
        return name
    if username:
        return f"@{username}"
    return "—"
