"""Pro, gifts and invitations, and every payment in Telegram Stars."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from functools import partial

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, PreCheckoutQuery

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, invoice_link, menu_message, replace_text
from app.handlers.donate import donation_for, thank_donor
from app.handlers.states import CodeInput
from app.i18n import count, number, t, telegram_language
from app.integrations.telegram import call_with_retry, notify_user
from app.keyboards.callbacks import NavCb
from app.keyboards.common import PRIMARY, SUCCESS, back_button, btn
from app.services.growth_service import GIFT_PREFIX, share_url
from app.services.pro_service import Plan, discount, gift_plans, on_sale, plan_for, plans, promo_on
from app.ui.screen import Row, Screen

logger = logging.getLogger(__name__)
router = Router(name="pro")


def _date(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%d.%m.%Y")


def _promo_text(services: Services, lang: str) -> str:
    last = services.config.pro_promo_until
    return t(lang, "pro.promo", until=last.strftime("%d.%m.%Y") if last else "")


async def _plan_button(bot: Bot, services: Services, lang: str, plan: Plan) -> InlineKeyboardButton | None:
    period = count(lang, "month", plan.months)
    if plan.double:
        period = f"{plan.months} + {period}"
    label = t(lang, "pro.plan", period=period, price=number(lang, plan.price))
    if off := discount(services.config, plan):
        label = t(lang, "pro.plan_off", plan=label, off=off)
    link = await invoice_link(
        bot,
        title=t(lang, "gift.invoice_title" if plan.gift else "pro.invoice_title_n", months=plan.total_months),
        description=t(lang, "gift.invoice_desc" if plan.gift else "pro.invoice_desc_n", months=plan.total_months),
        label="Pro",
        payload=plan.payload,
        stars=plan.price,
    )
    if link is None:
        return None
    return InlineKeyboardButton(text=label, url=link, style=SUCCESS if plan.months == 12 else None)


async def _plan_rows(bot: Bot, services: Services, lang: str, offered: list[Plan]) -> list[Row]:
    buttons = await asyncio.gather(*(_plan_button(bot, services, lang, plan) for plan in offered))
    sold = [[button] for button in buttons if button is not None]
    return [t(lang, "pro.group_plans"), *sold] if sold else []


async def pro_screen(services: Services, bot: Bot, user: User, lang: str) -> Screen:
    config = services.config
    until = await services.pro.until(user.id)
    a_day = config.ai_daily_requests_per_user
    ai = t(lang, "pro.ai_a_day", requests=count(lang, "request", a_day)) if a_day else ""
    parts = [
        t(lang, "pro.status_on", until=_date(until)) if await services.pro.is_pro(user.id) else t(lang, "pro.status_off"),
        t(lang, "pro.body", spam=config.spam_max_count, ai=ai),
        t(lang, "pro.terms"),
    ]
    if not await services.pro.is_pro(user.id) and await services.pro.trial_waits(user.id):
        parts.insert(1, await services.pro_needed(user.id, lang))
    if promo_on(config):
        parts.insert(1, _promo_text(services, lang))
    buttons = await _plan_rows(bot, services, lang, plans(config))
    if not buttons:
        parts.append(t(lang, "pay.unavailable"))
    buttons.append([btn(t(lang, "gift.btn"), NavCb(to="gift").pack()), btn(t(lang, "ref.btn"), NavCb(to="ref").pack())])
    buttons.append([btn(t(lang, "code.btn"), NavCb(to="code").pack())])
    return Screen("pro", "\n\n".join(parts), [*buttons, [back_button(lang, "main")]])


def _send_gift(lang: str, link: str, months: int, label: str) -> InlineKeyboardButton:
    text = t(lang, "gift.share_text", period=count(lang, "month", months))
    return InlineKeyboardButton(text=label, url=share_url(link, text), style=SUCCESS)


async def gift_screen(services: Services, bot: Bot, user: User, lang: str) -> Screen:
    buttons = await _plan_rows(bot, services, lang, gift_plans(services.config))
    text = t(lang, "gift.body")
    if promo_on(services.config):
        text += "\n\n" + _promo_text(services, lang)
    if not buttons:
        text += "\n\n" + t(lang, "pay.unavailable")
    # The message with the link may have been lost or deleted, and the gift is paid for.
    gifts = await services.growth.unopened_gifts(user.id)
    if gifts:
        buttons.append(t(lang, "gift.unopened"))
    for link, months in gifts:
        buttons.append([_send_gift(lang, link, months, t(lang, "gift.btn_unopened", period=count(lang, "month", months)))])
    return Screen("pro", text, [*buttons, [back_button(lang, "pro")]])


async def ref_screen(services: Services, user: User, lang: str) -> Screen:
    prefs = await services.settings.prefs(user.id)
    link = services.growth.ref_link(user.id)
    config = services.config
    days = count(lang, "day", config.ref_bonus_days)
    text = t(
        lang,
        "ref.body",
        days=days,
        link=link,
        count=int(prefs.get("ref.count") or 0),
        earned=int(prefs.get("ref.days") or 0),
        max=config.ref_max_rewards,
    )
    url = share_url(link, t(lang, "ref.share_text", days=days))
    share = InlineKeyboardButton(text=t(lang, "ref.btn_share"), url=url, style=PRIMARY)
    return Screen("pro", text, [[share], [back_button(lang, "pro")]])


@router.callback_query(NavCb.filter(F.to == "gift"))
async def on_gift(callback: CallbackQuery, bot: Bot, services: Services, user: User, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await gift_screen(services, bot, user, lang), edit=menu_message(callback))
    await answer(callback)


@router.callback_query(NavCb.filter(F.to == "ref"))
async def on_ref(callback: CallbackQuery, services: Services, user: User, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await ref_screen(services, user, lang), edit=menu_message(callback))
    await answer(callback)


@router.callback_query(NavCb.filter(F.to == "code"))
async def on_code(callback: CallbackQuery, services: Services, lang: str, state: FSMContext) -> None:
    screen = Screen("pro", t(lang, "code.prompt"), [[back_button(lang, "pro")]])
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    await state.set_state(CodeInput.use)
    await answer(callback)


@router.message(CodeInput.use, F.chat.type == "private", F.text)
async def on_code_typed(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    typed = message.text or ""
    result = await services.growth.use_code(user, typed)
    text = services.growth.code_answer(lang, result, typed)
    if result.status == "not_found":
        text += "\n" + t(lang, "code.retry")
        if user.telegram_id in services.config.admin_ids:
            text += "\n\n" + t(lang, "code.where_to_make")
    else:
        await state.clear()
    await message.answer(text)


@router.callback_query(NavCb.filter(F.to == "promo_off"))
async def on_promo_off(callback: CallbackQuery, services: Services, user: User, lang: str) -> None:
    await services.settings.set(user.id, "promo.off", True)
    await replace_text(callback, t(lang, "promo.off_done"), None)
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
    plan = on_sale(services.config, query.invoice_payload)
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
            code = await services.growth.create_gift(user.id, plan.total_months, plan.days, payment.total_amount, tx)
        else:
            details = {"stars": payment.total_amount, "months": plan.total_months, "recurring": bool(payment.is_recurring), "tx": tx}
            record = partial(services.audit.log_in, user_id=user.id, action="pro.paid", **details)
            until = await services.pro.paid(user.id, payment.subscription_expiration_date, days=plan.days, record=record)
    if plan is None:
        await thank_donor(bot, user, lang, payment.total_amount)
        return
    if plan.gift:
        link = services.growth.link(GIFT_PREFIX + code)
        text = t(lang, "gift.ready", period=count(lang, "month", plan.total_months), link=link)
        markup = InlineKeyboardMarkup(inline_keyboard=[[_send_gift(lang, link, plan.total_months, t(lang, "gift.btn_send"))]])
        await notify_user(bot, message.chat.id, text, reply_markup=markup)
        return
    await notify_user(bot, message.chat.id, t(lang, "pro.thanks", until=_date(until)))
