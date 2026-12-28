"""The buttons under the weekly card in the DM: send it to the chat, or no more such cards."""

from __future__ import annotations

import logging

from aiogram import Bot, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message, start_refusal
from app.i18n import t
from app.integrations.telegram import SEND_ERRORS, ChatSender, Clip
from app.keyboards.callbacks import RecapCb
from app.services.recap_service import RECAP

logger = logging.getLogger(__name__)
router = Router(name="recap")


def _card(message: Message | None) -> Clip | None:
    """The very card the person sees above the button."""
    if message is None:
        return None
    if message.animation:
        return Clip(message.animation.file_id)
    return Clip(message.photo[-1].file_id, moving=False) if message.photo else None


async def _without_buttons(callback: CallbackQuery) -> None:
    if (message := menu_message(callback)) is not None:
        try:
            await message.edit_reply_markup(reply_markup=None)
        except TelegramBadRequest:
            pass


@router.callback_query(RecapCb.filter())
async def on_recap(callback: CallbackQuery, callback_data: RecapCb, bot: Bot, services: Services, user: User, lang: str) -> None:
    if callback_data.action == "off":
        await services.settings.set(user.id, "recap.weekly", False)
        await _without_buttons(callback)
        await answer(callback, t(lang, "recap.off_done"), show_alert=True)
        return
    card = _card(menu_message(callback))
    chat = await services.business.get_chat(user.id, callback_data.chat_id)
    if callback_data.action != "send" or card is None or chat is None:
        await answer(callback, t(lang, "err.callback_expired"))
        return
    problem = await start_refusal(services, user, lang, RECAP)
    connection = await services.business.active_for_user(user.id)
    if problem is None and not chat.is_allowed:
        problem = t(lang, "chats.allow_first")
    if problem is None and (connection is None or not connection.can("can_reply")):
        problem = t(lang, "recap.cannot_send")
    if problem is not None or connection is None:
        await answer(callback, problem, show_alert=True)
        return
    await _without_buttons(callback)  # before the sending: a second press must not send it twice
    try:
        await ChatSender(bot, chat.chat_id, connection.connection_id, max_flood_wait=10).send_clip(card)
    except SEND_ERRORS as exc:
        logger.info("the weekly card of user %s is not sent: %s", user.id, exc)
        await answer(callback, t(lang, "recap.cannot_send"), show_alert=True)
        return
    await answer(callback, t(lang, "recap.sent"))
