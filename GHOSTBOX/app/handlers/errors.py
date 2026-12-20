"""Last line of defence: log unexpected errors and tell the user something went wrong."""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import ErrorEvent

from app.container import Services
from app.i18n import t

logger = logging.getLogger(__name__)
router = Router(name="errors")


@router.errors()
async def on_error(event: ErrorEvent, services: Services) -> bool:
    exc = event.exception
    update = event.update
    lang = services.config.default_language
    if isinstance(exc, TelegramBadRequest) and "query is too old" in str(exc).lower():
        return True  # the user pressed a button long ago; nothing to do
    logger.error("unhandled error in update %s: %s", update.update_id, exc, exc_info=exc)
    try:
        if update.callback_query is not None:
            await update.callback_query.answer(t(lang, "err.generic"), show_alert=True)
        elif update.message is not None and update.message.chat.type == "private":
            await update.message.answer(t(lang, "err.generic"))
    except Exception:
        pass
    return True
