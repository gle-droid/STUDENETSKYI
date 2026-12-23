"""Last line of defence: log unexpected errors and tell the user something went wrong."""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import ErrorEvent, SuccessfulPayment
from aiogram.types.update import UpdateTypeLookupError

from app.container import Services
from app.handlers.donate import donation_for
from app.i18n import t, telegram_language
from app.integrations.telegram import notify_user

logger = logging.getLogger(__name__)
router = Router(name="errors")


@router.errors()
async def on_error(event: ErrorEvent, services: Services) -> bool:
    exc = event.exception
    update = event.update
    try:
        sender = getattr(update.event, "from_user", None)
    except UpdateTypeLookupError:
        return True  # aiogram could not read this update: it has said so in the log and left only the number
    lang = telegram_language(sender.language_code if sender else None, services.config.default_language)
    if isinstance(exc, TelegramBadRequest) and "query is too old" in str(exc).lower():
        return True  # the user pressed a button long ago; nothing to do
    logger.error("unhandled error in update %s: %s", update.update_id, exc, exc_info=exc)
    try:
        if update.callback_query is not None:
            await update.callback_query.answer(t(lang, "err.generic"), show_alert=True)
        elif update.message is not None and update.message.successful_payment is not None:
            await _payment_not_saved(services, update.message.chat.id, lang, update.message.successful_payment)
        elif update.message is not None and update.message.chat.type == "private":
            await update.message.answer(t(lang, "err.generic"))
    except Exception:
        pass
    return True


async def _payment_not_saved(services: Services, chat_id: int, lang: str, payment: SuccessfulPayment) -> None:
    """The money has been paid: nobody may hear "try again" and pay twice. The purchase can be added from Telegram's own list."""
    if donation_for(payment.invoice_payload) is not None:
        await notify_user(services.bot, chat_id, t(lang, "donate.thanks", stars=payment.total_amount))
        return
    await notify_user(services.bot, chat_id, t(lang, "pay.not_saved", section=t(lang, "menu.pro")))
    admin_lang = services.config.default_language
    for admin_id in services.config.admin_ids:
        await notify_user(services.bot, admin_id, t(admin_lang, "admin.payment_not_saved", button=t(admin_lang, "admin.btn_restore")))
