"""Small keyboard helpers shared by several screens."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.i18n import t
from app.keyboards.callbacks import NavCb

SUCCESS = "success"  # green
PRIMARY = "primary"  # blue
DANGER = "danger"  # red


def btn(text: str, callback_data: str, style: str | None = None) -> InlineKeyboardButton:
    """Inline button; `style` colours it (Bot API: success/primary/danger)."""
    return InlineKeyboardButton(text=text, callback_data=callback_data, style=style)


def back_button(lang: str, to: str = "main") -> InlineKeyboardButton:
    return btn(t(lang, "btn.back"), NavCb(to=to).pack(), DANGER)


def renew_markup(lang: str) -> InlineKeyboardMarkup:
    """The button under a reminder: opens the Pro section with the periods."""
    return InlineKeyboardMarkup(inline_keyboard=[[btn(t(lang, "pro.btn_renew"), NavCb(to="pro").pack(), SUCCESS)]])


def confirm_kb(lang: str, yes_data: str, no_data: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                btn(t(lang, "btn.yes"), yes_data, DANGER),
                btn(t(lang, "btn.no"), no_data, PRIMARY),
            ]
        ]
    )


def rows(buttons: list[InlineKeyboardButton], per_row: int) -> list[list[InlineKeyboardButton]]:
    return [buttons[i : i + per_row] for i in range(0, len(buttons), per_row)]
