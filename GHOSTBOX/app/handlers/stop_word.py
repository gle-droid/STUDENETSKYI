"""The other person in a Business chat writes "стоп"/"stop": GHOSTBOX stops sending to them right away."""

from __future__ import annotations

from aiogram import Bot

from app.container import Services
from app.i18n import t
from app.integrations.telegram import notify_user
from app.services.spam_service import TASK_TYPE
from app.utils.formatting import h

STOP_WORDS = {"стоп", "stop"}


def is_stop_word(text: str | None) -> bool:
    return bool(text) and text.strip().lower().strip("!.") in STOP_WORDS


async def stop_spam(services: Services, bot: Bot, user_id: int, owner_telegram_id: int, chat_id: int, chat_title: str, lang: str) -> bool:
    """Stop a running `.spam` in this chat and tell the owner. True if something was stopped."""
    stopped = await services.tasks.cancel_where(user_id, chat_id, TASK_TYPE)
    if stopped:
        await services.audit.log(user_id, "spam.stopped_by_partner", chat_id=chat_id, stopped=len(stopped))
        await notify_user(bot, owner_telegram_id, t(lang, "spam.stopped_by_partner", chat=h(chat_title)))
    return bool(stopped)
