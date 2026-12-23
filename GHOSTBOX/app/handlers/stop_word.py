"""The other person in a Business chat writes "стоп"/"stop": GHOSTBOX stops the `.spam` running there right away."""

from __future__ import annotations

from aiogram import Bot
from aiogram.types import Message

from app.container import Services
from app.i18n import t
from app.integrations.telegram import notify_user
from app.services.business_service import ConnectionInfo, chat_title
from app.services.spam_service import TASK_TYPE
from app.utils.formatting import h

STOP_WORDS = {"стоп", "stop"}


def is_stop_word(text: str | None) -> bool:
    return bool(text) and text.strip().lower().strip("!.") in STOP_WORDS


async def stop_spam_on_request(services: Services, bot: Bot, info: ConnectionInfo, message: Message) -> bool:
    """Handle an incoming message: "стоп" stops `.spam` in this chat, and the owner is told. True if something was stopped.

    Runs before every other check, so it works in a muted or forbidden chat and after Pro has ended too.
    """
    if not is_stop_word(message.text or message.caption):
        return False
    stopped = await services.tasks.cancel_where(info.user_id, message.chat.id, TASK_TYPE)
    if not stopped:
        return False
    await services.audit.log(info.user_id, "spam.stopped_by_partner", chat_id=message.chat.id, stopped=len(stopped))
    user = await services.users.get(info.user_id)
    if user is not None:
        lang = services.settings.resolve_language(await services.settings.prefs(user.id), user.language_code)
        await notify_user(bot, user.telegram_id, t(lang, "spam.stopped_by_partner", chat=h(chat_title(message.chat))))
    return True
