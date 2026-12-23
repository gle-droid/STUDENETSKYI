"""Donations in Telegram Stars: fixed amounts, a thank-you, and nothing else (they never give Pro).

The pre-checkout and successful-payment handlers live in `pro.py`; they ask `donation_for` first.
"""

from __future__ import annotations

import asyncio

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, invoice_link, menu_message
from app.i18n import t
from app.integrations.telegram import notify_user
from app.keyboards.callbacks import NavCb
from app.keyboards.common import back_button
from app.ui.screen import Screen

router = Router(name="donate")

AMOUNTS = (1, 10, 100, 1000)
PAYLOAD_PREFIX = "donate_"


def donation_for(payload: str) -> int | None:
    """The number of Stars a donation invoice asks for, or None if it is not a donation."""
    return next((amount for amount in AMOUNTS if payload == f"{PAYLOAD_PREFIX}{amount}"), None)


async def _amount_button(bot: Bot, lang: str, amount: int) -> InlineKeyboardButton | None:
    title = t(lang, "donate.invoice_title")
    description = t(lang, "donate.invoice_desc")
    link = await invoice_link(bot, title=title, description=description, label=title, payload=f"{PAYLOAD_PREFIX}{amount}", stars=amount)
    return InlineKeyboardButton(text=f"{amount} ⭐", url=link) if link else None


async def donate_screen(bot: Bot, lang: str) -> Screen:
    made = await asyncio.gather(*(_amount_button(bot, lang, amount) for amount in AMOUNTS))
    buttons = [button for button in made if button is not None]
    text = t(lang, "donate.body")
    if not buttons:
        text += "\n\n" + t(lang, "pay.unavailable")
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([back_button(lang, "main")])
    return Screen("donate", text, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(NavCb.filter(F.to == "donate"))
async def on_donate(callback: CallbackQuery, bot: Bot, services: Services, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await donate_screen(bot, lang), edit=menu_message(callback))
    await answer(callback)


async def thank_donor(bot: Bot, user: User, lang: str, stars: int) -> None:
    """Thank the donor. The admins are not messaged: with many users that would be spam."""
    await notify_user(bot, user.telegram_id, t(lang, "donate.thanks", stars=stars))
