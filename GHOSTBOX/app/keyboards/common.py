"""Small keyboard helpers shared by several screens."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.i18n import t
from app.keyboards.callbacks import NavCb, TaskCb

SUCCESS = "success"  # green
PRIMARY = "primary"  # blue
DANGER = "danger"  # red


def btn(text: str, callback_data: str, style: str | None = None) -> InlineKeyboardButton:
    """Inline button; `style` colours it (Bot API: success/primary/danger)."""
    return InlineKeyboardButton(text=text, callback_data=callback_data, style=style)


def url_btn(text: str, url: str, style: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, url=url, style=style)


def back_button(lang: str, to: str = "main") -> InlineKeyboardButton:
    return btn(t(lang, "btn.back"), NavCb(to=to).pack(), DANGER)


def back_kb(lang: str, to: str = "main") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[back_button(lang, to)]])


def stop_task_kb(lang: str, task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[btn(t(lang, "btn.stop"), TaskCb(action="stop", task_id=task_id).pack(), DANGER)]])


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
