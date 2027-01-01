"""Small keyboard helpers shared by several screens."""

from __future__ import annotations

import math
from collections.abc import Callable

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.i18n import t
from app.keyboards.callbacks import ChatCb, NavCb, SetCb

SUCCESS = "success"  # green
PRIMARY = "primary"  # blue
DANGER = "danger"  # red


def btn(text: str, callback_data: str, style: str | None = None) -> InlineKeyboardButton:
    """Inline button; `style` colours it (Bot API: success/primary/danger)."""
    return InlineKeyboardButton(text=text, callback_data=callback_data, style=style)


def back_button(lang: str, to: str | CallbackData = "main") -> InlineKeyboardButton:
    """`to`: the name of a menu section, or the callback data of the screen above this one."""
    return btn(t(lang, "btn.back"), (NavCb(to=to) if isinstance(to, str) else to).pack(), DANGER)


def renew_markup(lang: str) -> InlineKeyboardMarkup:
    """The button under a reminder: opens the Pro section with the periods."""
    return InlineKeyboardMarkup(inline_keyboard=[[btn(t(lang, "pro.btn_renew"), NavCb(to="pro").pack(), SUCCESS)]])


def catch_button(lang: str) -> InlineKeyboardButton:
    """Switches anti-delete on for every chat of the bot."""
    return btn(t(lang, "antidelete.btn_on"), SetCb(key="catch").pack(), SUCCESS)


def catch_markup(lang: str, chat_id: int | None, is_on: bool) -> InlineKeyboardMarkup:
    """Under "where to catch deleted messages?". `chat_id`: the chat the command was written in."""

    def choice(key: str, action: str, style: str | None = None) -> list[InlineKeyboardButton]:
        return [btn(t(lang, key), ChatCb(action=action, chat_id=chat_id or 0).pack(), style)]

    layout = [choice("antidelete.btn_here", "catch_here", SUCCESS)] if chat_id is not None else []
    layout.append(choice("antidelete.btn_all", "catch_all", PRIMARY if layout else SUCCESS))
    if is_on:
        layout.append(choice("antidelete.btn_off", "catch_off"))
    return InlineKeyboardMarkup(inline_keyboard=layout)


def invite_markup(lang: str) -> InlineKeyboardMarkup:
    """Under the invitation to connect the bot."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [btn(t(lang, "biz.btn_howto"), NavCb(to="biz_howto").pack(), SUCCESS)],
            [btn(t(lang, "promo.btn_enough"), NavCb(to="promo_off").pack())],
        ]
    )


def promo_markup(lang: str) -> InlineKeyboardMarkup:
    """Under the news about a promotion: the periods, and the way out of such news."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [btn(t(lang, "promo.btn_open"), NavCb(to="pro").pack(), SUCCESS)],
            [btn(t(lang, "promo.btn_off"), NavCb(to="promo_off").pack())],
        ]
    )


def toggle(label: str, on: object, callback_data: str) -> InlineKeyboardButton:
    """A switch: green when it is on."""
    return btn(f"{'✅' if on else '❌'} {label}", callback_data, SUCCESS if on else None)


def confirm_row(yes: str, yes_data: str, no: str, no_data: str) -> list[InlineKeyboardButton]:
    return [btn(yes, yes_data, DANGER), btn(no, no_data)]


def rows(buttons: list[InlineKeyboardButton], per_row: int) -> list[list[InlineKeyboardButton]]:
    return [buttons[i : i + per_row] for i in range(0, len(buttons), per_row)]


def pager(lang: str, page: int, total: int, per_page: int, to: Callable[[int], CallbackData]) -> list[list[InlineKeyboardButton]]:
    """◀️ 2/5 ▶️ under a long list, no row at all when everything fits on one page. `to`: the callback data of a page."""
    pages = math.ceil(total / per_page)
    if pages < 2:
        return []
    row = [btn(f"{page + 1}/{pages}", to(page).pack())]
    if page > 0:
        row.insert(0, btn(t(lang, "btn.prev"), to(page - 1).pack()))
    if page + 1 < pages:
        row.append(btn(t(lang, "btn.next"), to(page + 1).pack()))
    return [row]
