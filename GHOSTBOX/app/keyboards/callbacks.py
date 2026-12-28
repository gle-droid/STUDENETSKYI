"""Callback data factories (each packed value stays well under Telegram's 64-byte limit).

A modified client can send any callback data. Numbers that no real button carries (a negative page,
an id that does not fit the database) fail to unpack, so the press ends in "this button is outdated".
"""

from __future__ import annotations

from typing import Annotated

from aiogram.filters.callback_data import CallbackData
from pydantic import Field

Id = Annotated[int, Field(ge=-(2**62), le=2**62)]
Page = Annotated[int, Field(ge=0, le=1_000_000)]
Minutes = Annotated[int, Field(ge=0, le=100_000)]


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
    chat_id: Id = 0
    page: Page = 0


class TaskCb(CallbackData, prefix="t"):
    action: str
    task_id: Id = 0


class AiCb(CallbackData, prefix="ai"):
    action: str
    value: str = ""


class ArcCb(CallbackData, prefix="ar"):
    action: str
    chat_id: Id = 0
    period: str = "all"
    media: int = 1


class PrintCb(CallbackData, prefix="pr"):
    chat_id: Id
    page: Page = 0
    minutes: Minutes = 0


class GhostCb(CallbackData, prefix="gh"):
    """A ghost copy in the DM: which business chat and message it came from (also used to route replies)."""

    action: str  # read / noop / reply / cancel
    chat_id: Id
    message_id: Id


class RecapCb(CallbackData, prefix="rc"):
    """Under the weekly card."""

    action: str  # send / off
    chat_id: Id = 0


class CodeCb(CallbackData, prefix="pc"):
    """A promo code in the admin section."""

    action: str  # show / delete / delete_yes
    code_id: Id


class SoundCb(CallbackData, prefix="snd"):
    action: str  # clear / cancel
