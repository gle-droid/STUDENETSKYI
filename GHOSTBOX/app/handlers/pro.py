"""GHOSTBOX Pro screen and Telegram Stars payments (subscription, 30 days)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, Message, PreCheckoutQuery

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message
from app.i18n import t
from app.keyboards.callbacks import NavCb
from app.keyboards.common import back_button
from app.services.pro_service import PAYLOAD, SUBSCRIPTION_PERIOD
from app.ui.screen import Screen

logger = logging.getLogger(__name__)
router = Router(name="pro")


def _date(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%d.%m.%Y")


async def pro_screen(services: Services, bot: Bot, user: User, lang: str) -> Screen:
    config = services.config
    until = await services.pro.until(user.id)
    active = await services.pro.is_pro(user.id)
    status = t(lang, "pro.status_on", until=_date(until)) if active else t(lang, "pro.status_off")
    text = t(
        lang,
        "pro.body",
        status=status,
        price=config.pro_price_stars,
        free_spam=config.free_spam_max,
        spam=config.spam_max_count,
        free_ai=config.free_ai_daily_requests,
        ai=config.ai_daily_requests_per_user,
    )
    rows = []
    try:
        link = await bot.create_invoice_link(
            title=t(lang, "pro.invoice_title"),
            description=t(lang, "pro.invoice_desc"),
            payload=PAYLOAD,
            currency="XTR",
            prices=[LabeledPrice(label="Pro", amount=config.pro_price_stars)],
            subscription_period=SUBSCRIPTION_PERIOD,
        )
        label = t(lang, "pro.btn_extend" if active else "pro.btn_buy", price=config.pro_price_stars)
        rows.append([InlineKeyboardButton(text=label, url=link, style="success")])
    except Exception as exc:  # payments may be unavailable; the screen still explains Pro
        logger.warning("cannot create Pro invoice link: %s", exc)
    rows.append([back_button(lang, "main")])
    return Screen("pro", text, InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(Command("pro"), F.chat.type == "private")
async def cmd_pro(message: Message, bot: Bot, services: Services, user: User, lang: str) -> None:
    await services.ui.show(message.chat.id, lang, await pro_screen(services, bot, user, lang))


@router.callback_query(NavCb.filter(F.to == "pro"))
async def on_pro(callback: CallbackQuery, bot: Bot, services: Services, user: User, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await pro_screen(services, bot, user, lang), edit=menu_message(callback))
    await answer(callback)


@router.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery) -> None:
    if query.invoice_payload != PAYLOAD or query.currency != "XTR":
        await query.answer(ok=False, error_message="Unknown purchase")
        return
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_paid(message: Message, services: Services, user: User, lang: str) -> None:
    payment = message.successful_payment
    if payment is None or payment.invoice_payload != PAYLOAD:
        return
    until = await services.pro.paid(user.id, payment.subscription_expiration_date)
    await services.audit.log(
        user.id,
        "pro.paid",
        stars=payment.total_amount,
        recurring=bool(payment.is_recurring),
        charge=payment.telegram_payment_charge_id[:12],
    )
    await message.answer(t(lang, "pro.thanks", until=_date(until)))
