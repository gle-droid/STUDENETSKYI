"""GHOSTBOX Pro screen and Telegram Stars payments (subscription, 30 days)."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from functools import partial

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, PreCheckoutQuery

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, invoice_link, menu_message
from app.handlers.donate import donation_for, thank_donor
from app.i18n import t, telegram_language
from app.integrations.telegram import call_with_retry, notify_user
from app.keyboards.callbacks import NavCb
from app.keyboards.common import back_button
from app.services.growth_service import GIFT_PREFIX, share_url
from app.services.pro_service import Plan, discount, gift_plans, plan_for, plans
from app.ui.screen import Screen

logger = logging.getLogger(__name__)
router = Router(name="pro")


def _date(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%d.%m.%Y")


async def _plan_button(bot: Bot, services: Services, lang: str, plan: Plan) -> InlineKeyboardButton | None:
    config = services.config
    key = "pro.plan_1" if plan.months == 1 else "pro.plan_n"
    label = t(lang, key, months=plan.months, price=plan.price)
    off = discount(config, plan)
    if off:
        label += " " + t(lang, "pro.plan_off", off=off)
    link = await invoice_link(
        bot,
        title=t(lang, "gift.invoice_title" if plan.gift else "pro.invoice_title_n", months=plan.months),
        description=t(lang, "gift.invoice_desc" if plan.gift else "pro.invoice_desc_n", months=plan.months),
        label="Pro",
        payload=plan.payload,
        stars=plan.price,
    )
    if link is None:
        return None
    return InlineKeyboardButton(text=label, url=link, style="success" if plan.months == 12 else None)


async def _plan_rows(bot: Bot, services: Services, lang: str, offered: list[Plan]) -> list[list[InlineKeyboardButton]]:
    buttons = await asyncio.gather(*(_plan_button(bot, services, lang, plan) for plan in offered))
    return [[button] for button in buttons if button is not None]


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
    rows = await _plan_rows(bot, services, lang, plans(config))
    if not rows:
        text += "\n\n" + t(lang, "pay.unavailable")
    rows.append(
        [
            InlineKeyboardButton(text=t(lang, "gift.btn"), callback_data=NavCb(to="gift").pack()),
            InlineKeyboardButton(text=t(lang, "ref.btn"), callback_data=NavCb(to="ref").pack()),
        ]
    )
    rows.append([back_button(lang, "main")])
    return Screen("pro", text, InlineKeyboardMarkup(inline_keyboard=rows))


def _send_gift(lang: str, link: str, months: int, label: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=label, url=share_url(link, t(lang, "gift.share_text", months=months)), style="success")


async def gift_screen(services: Services, bot: Bot, user: User, lang: str) -> Screen:
    rows = await _plan_rows(bot, services, lang, gift_plans(services.config))
    text = t(lang, "gift.body")
    if not rows:
        text += "\n\n" + t(lang, "pay.unavailable")
    # The message with the link may have been lost or deleted, and the gift is paid for.
    gifts = await services.growth.unopened_gifts(user.id)
    if gifts:
        text += "\n\n" + t(lang, "gift.unopened")
    rows += [[_send_gift(lang, link, months, t(lang, "gift.btn_unopened", months=months))] for link, months in gifts]
    rows.append([back_button(lang, "pro")])
    return Screen("pro", text, InlineKeyboardMarkup(inline_keyboard=rows))


async def ref_screen(services: Services, user: User, lang: str) -> Screen:
    prefs = await services.settings.prefs(user.id)
    link = services.growth.ref_link(user.id)
    config = services.config
    text = t(
        lang,
        "ref.body",
        days=config.ref_bonus_days,
        link=link,
        count=int(prefs.get("ref.count") or 0),
        earned=int(prefs.get("ref.days") or 0),
        max=config.ref_max_rewards,
    )
    share = share_url(link, t(lang, "ref.share_text", days=config.ref_bonus_days))
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t(lang, "ref.btn_share"), url=share, style="success")],
            [back_button(lang, "pro")],
        ]
    )
    return Screen("pro", text, markup)


@router.callback_query(NavCb.filter(F.to == "gift"))
async def on_gift(callback: CallbackQuery, bot: Bot, services: Services, user: User, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await gift_screen(services, bot, user, lang), edit=menu_message(callback))
    await answer(callback)


@router.callback_query(NavCb.filter(F.to == "ref"))
async def on_ref(callback: CallbackQuery, services: Services, user: User, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await ref_screen(services, user, lang), edit=menu_message(callback))
    await answer(callback)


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
    price = plan.price if plan else donation_for(query.invoice_payload)
    refusal = None
    if price is None or query.currency != "XTR" or query.total_amount != price:
        lang = telegram_language(query.from_user.language_code, services.config.default_language)
        refusal = t(lang, "pay.outdated")
    # Without an answer in time Telegram cancels the payment, so one lost request must not decide.
    await call_with_retry(lambda: query.answer(ok=refusal is None, error_message=refusal), max_flood_wait=3)


@router.message(F.successful_payment)
async def on_paid(message: Message, bot: Bot, services: Services, user: User, lang: str) -> None:
    payment = message.successful_payment
    if payment is None:
        return
    tx = payment.telegram_payment_charge_id
    plan = plan_for(services.config, payment.invoice_payload)
    code, until = "", 0
    async with services.pro.payments:
        if await services.audit.payment_known(tx):
            logger.warning("payment update delivered twice, ignored")  # Telegram repeats an update after a crash
            return
        if donation_for(payment.invoice_payload) is not None:
            await services.audit.log(user.id, "donate.paid", stars=payment.total_amount, tx=tx)
        elif plan is None:
            logger.error("payment for an unknown product: %s", payment.invoice_payload)
            return
        elif plan.gift:
            code = await services.growth.create_gift(user.id, plan.months, plan.days, payment.total_amount, tx)
        else:
            details = {"stars": payment.total_amount, "months": plan.months, "recurring": bool(payment.is_recurring), "tx": tx}
            record = partial(services.audit.log_in, user_id=user.id, action="pro.paid", **details)
            until = await services.pro.paid(user.id, payment.subscription_expiration_date, days=plan.days, record=record)
    if plan is None:
        await thank_donor(bot, user, lang, payment.total_amount)
        return
    if plan.gift:
        link = services.growth.link(GIFT_PREFIX + code)
        markup = InlineKeyboardMarkup(inline_keyboard=[[_send_gift(lang, link, plan.months, t(lang, "gift.btn_send"))]])
        await notify_user(bot, message.chat.id, t(lang, "gift.ready", months=plan.months, link=link), reply_markup=markup)
        return
    await notify_user(bot, message.chat.id, t(lang, "pro.thanks", until=_date(until)))
