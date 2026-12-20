"""Small keyboard helpers shared by several screens."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.i18n import t
from app.keyboards.callbacks import NavCb, TaskCb


def back_button(lang: str, to: str = "main") -> InlineKeyboardButton:
    return InlineKeyboardButton(text=t(lang, "btn.back"), callback_data=NavCb(to=to).pack())


def back_kb(lang: str, to: str = "main") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[back_button(lang, to)]])


def stop_task_kb(lang: str, task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=t(lang, "btn.stop"), callback_data=TaskCb(action="stop", task_id=task_id).pack())]]
    )


def confirm_kb(lang: str, yes_data: str, no_data: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=t(lang, "btn.yes"), callback_data=yes_data),
                InlineKeyboardButton(text=t(lang, "btn.no"), callback_data=no_data),
            ]
        ]
    )


def rows(buttons: list[InlineKeyboardButton], per_row: int) -> list[list[InlineKeyboardButton]]:
    return [buttons[i : i + per_row] for i in range(0, len(buttons), per_row)]
