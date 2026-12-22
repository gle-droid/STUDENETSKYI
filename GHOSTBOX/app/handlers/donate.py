"""Donations in Telegram Stars: fixed amounts, a thank-you, and nothing else (they never give Pro).

The pre-checkout and successful-payment handlers live in `pro.py`; they ask `donation_for` first.
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, SuccessfulPayment

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message
from app.i18n import t
from app.integrations.telegram import notify_user
from app.keyboards.callbacks import NavCb
from app.keyboards.common import back_button
from app.ui.screen import Screen
from app.utils.formatting import display_name, h

logger = logging.getLogger(__name__)
router = Router(name="donate")

AMOUNTS = (1, 10, 100, 1000)
PAYLOAD_PREFIX = "donate_"


def donation_for(payload: str) -> int | None:
    """The number of Stars a donation invoice asks for, or None if it is not a donation."""
    return next((amount for amount in AMOUNTS if payload == f"{PAYLOAD_PREFIX}{amount}"), None)


async def _amount_button(bot: Bot, lang: str, amount: int) -> InlineKeyboardButton | None:
    try:
        link = await bot.create_invoice_link(
            title=t(lang, "donate.invoice_title"),
            description=t(lang, "donate.invoice_desc"),
            payload=f"{PAYLOAD_PREFIX}{amount}",
            currency="XTR",
            prices=[LabeledPrice(label=t(lang, "donate.invoice_title"), amount=amount)],
        )
    except Exception as exc:  # payments may be unavailable; the screen still opens
        logger.warning("cannot create donation link (%s stars): %s", amount, exc)
        return None
    return InlineKeyboardButton(text=f"{amount} ⭐", url=link)


async def donate_screen(bot: Bot, lang: str) -> Screen:
    made = await asyncio.gather(*(_amount_button(bot, lang, amount) for amount in AMOUNTS))
    buttons = [button for button in made if button is not None]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([back_button(lang, "main")])
    return Screen("donate", t(lang, "donate.body"), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(NavCb.filter(F.to == "donate"))
async def on_donate(callback: CallbackQuery, bot: Bot, services: Services, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await donate_screen(bot, lang), edit=menu_message(callback))
    await answer(callback)


async def donated(services: Services, bot: Bot, user: User, lang: str, payment: SuccessfulPayment) -> None:
    """Thank the donor and tell the bot's admins."""
    stars = payment.total_amount
    await services.audit.log(user.id, "donate.paid", stars=stars, charge=payment.telegram_payment_charge_id[:12])
    await notify_user(bot, user.telegram_id, t(lang, "donate.thanks", stars=stars))
    name = h(display_name(user.first_name, user.last_name, user.username))
    for admin_id in services.config.admin_ids:
        if admin_id != user.telegram_id:
            await notify_user(bot, admin_id, t(services.config.default_language, "donate.admin", name=name, stars=stars))
