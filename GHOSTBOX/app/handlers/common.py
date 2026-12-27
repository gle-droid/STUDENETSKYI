"""Small helpers for handlers."""

from __future__ import annotations

import html
import logging
import re

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, LabeledPrice, Message

from app.container import Services
from app.database.models import User
from app.i18n import t
from app.integrations.telegram import SEND_ERRORS, call_with_retry

logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")
ALERT_LIMIT = 200  # Telegram limit for callback answer text


def menu_message(callback: CallbackQuery) -> Message | None:
    """The message a button belongs to, if it can still be edited."""
    return callback.message if isinstance(callback.message, Message) else None


async def replace_text(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    """Put `text` in place of the message under the button; one that is gone, too old or already changed stays as it is."""
    message = menu_message(callback)
    if message is None:
        return
    try:
        await message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        pass


def plain(text: str, limit: int = ALERT_LIMIT) -> str:
    """Callback notifications are plain text: drop HTML tags, decode entities, fit the limit."""
    value = html.unescape(_TAG_RE.sub("", text)).strip()
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


async def invoice_link(bot: Bot, *, title: str, description: str, label: str, payload: str, stars: int) -> str | None:
    """A link to pay in Telegram Stars. None: Telegram does not give one now, and the person is waiting for the screen."""
    try:
        return await call_with_retry(
            lambda: bot.create_invoice_link(
                title=title, description=description, payload=payload, currency="XTR", prices=[LabeledPrice(label=label, amount=stars)]
            ),
            max_flood_wait=3,
            attempts=2,
        )
    except SEND_ERRORS as exc:
        logger.warning("no invoice link for %s: %s", payload, exc)
        return None


async def start_refusal(services: Services, user: User, lang: str, feature: str | None = None) -> str | None:
    """Why a menu button may not start a feature now: the same checks as for its command. None = go ahead."""
    if not await services.pro.has_access(user.id, user.telegram_id):
        return t(lang, "pro.required", price=services.config.pro_price_stars)
    if feature is not None and not (await services.settings.prefs(user.id)).feature_on(feature):
        return t(lang, "chats.feature_off", title=t(lang, f"feat.{feature}.title"))
    return None


async def answer(callback: CallbackQuery, text: str | None = None, show_alert: bool = False) -> None:
    await callback.answer(plain(text) if text else None, show_alert=show_alert)
