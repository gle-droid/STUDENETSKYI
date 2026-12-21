"""GHOSTBOX Pro screen and Telegram Stars payments (subscription, 30 days)."""

from __future__ import annotations

import asyncio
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
from app.services.pro_service import Plan, discount, plan_for, plans
from app.ui.screen import Screen

logger = logging.getLogger(__name__)
router = Router(name="pro")


def _date(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%d.%m.%Y")


def renew_markup(lang: str) -> InlineKeyboardMarkup:
    """The button under a reminder: opens the Pro section with the periods."""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=t(lang, "pro.btn_renew"), callback_data=NavCb(to="pro").pack(), style="success")]]
    )


async def _plan_button(bot: Bot, services: Services, lang: str, plan: Plan) -> InlineKeyboardButton | None:
    config = services.config
    key = "pro.plan_1" if plan.months == 1 else "pro.plan_n"
    label = t(lang, key, months=plan.months, price=plan.price)
    off = discount(config, plan)
    if off:
        label += " " + t(lang, "pro.plan_off", off=off)
    try:
        link = await bot.create_invoice_link(
            title=t(lang, "pro.invoice_title_n", months=plan.months),
            description=t(lang, "pro.invoice_desc_n", months=plan.months),
            payload=plan.payload,
            currency="XTR",
            prices=[LabeledPrice(label="Pro", amount=plan.price)],
        )
    except Exception as exc:  # payments may be unavailable; the screen still explains Pro
        logger.warning("cannot create Pro invoice link (%s months): %s", plan.months, exc)
        return None
    return InlineKeyboardButton(text=label, url=link, style="success" if plan.months == 12 else None)


async def pro_screen(services: Services, bot: Bot, user: User, lang: str) -> Screen:
    config = services.config
    until = await services.pro.until(user.id)
    active = await services.pro.is_pro(user.id)
    status = t(lang, "pro.status_on", until=_date(until)) if active else t(lang, "pro.status_off")
    text = t(
        lang,
        "pro.body",
        status=status,
        spam=config.spam_max_count,
        ai=config.ai_daily_requests_per_user,
    )
    buttons = await asyncio.gather(*(_plan_button(bot, services, lang, plan) for plan in plans(config)))
    rows = [[b] for b in buttons if b is not None]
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
async def on_pre_checkout(query: PreCheckoutQuery, services: Services) -> None:
    plan = plan_for(services.config, query.invoice_payload)
    if plan is None or query.currency != "XTR" or query.total_amount != plan.price:
        await query.answer(ok=False, error_message="Unknown purchase")
        return
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_paid(message: Message, services: Services, user: User, lang: str) -> None:
    payment = message.successful_payment
    plan = plan_for(services.config, payment.invoice_payload) if payment else None
    if payment is None or plan is None:
        return
    until = await services.pro.paid(user.id, payment.subscription_expiration_date, days=plan.days)
    await services.audit.log(
        user.id,
        "pro.paid",
        stars=payment.total_amount,
        months=plan.months,
        recurring=bool(payment.is_recurring),
        charge=payment.telegram_payment_charge_id[:12],
    )
    await message.answer(t(lang, "pro.thanks", until=_date(until)))
