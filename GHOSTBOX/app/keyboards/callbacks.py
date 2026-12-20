"""Callback data factories (each packed value stays well under Telegram's 64-byte limit)."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData


class NavCb(CallbackData, prefix="n"):
    to: str


class CatCb(CallbackData, prefix="c"):
    cat: str


class FeatCb(CallbackData, prefix="f"):
    key: str
    action: str = "show"


class SetCb(CallbackData, prefix="s"):
    key: str
    value: str = ""


class ChatCb(CallbackData, prefix="ch"):
    action: str
    chat_id: int = 0
    page: int = 0


class TaskCb(CallbackData, prefix="t"):
    action: str
    task_id: int = 0


class AiCb(CallbackData, prefix="ai"):
    action: str
    value: str = ""


class ArcCb(CallbackData, prefix="ar"):
    action: str
    chat_id: int = 0
    period: str = "all"
    media: int = 1


class PrintCb(CallbackData, prefix="pr"):
    chat_id: int
    page: int = 0
    minutes: int = 0


class FcCb(CallbackData, prefix="fc"):
    action: str
    value: str = ""


class SpamOkCb(CallbackData, prefix="so"):
    token: str
    choice: str  # once / 1d / 7d / no


class SpamRevokeCb(CallbackData, prefix="sr"):
    user_id: int  # GHOSTBOX id of the sender who holds the permission
