"""Where task notifications go: the owner's DM (private/business) or the group itself."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Any

from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup

from app.integrations.telegram import SEND_ERRORS, call_with_retry, notify_user

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TaskTarget:
    user_id: int
    owner_telegram_id: int
    chat_id: int
    chat_title: str
    kind: str  # private / business / group
    business_connection_id: str | None
    lang: str

    def to_config(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> TaskTarget:
        return cls(
            user_id=int(config["user_id"]),
            owner_telegram_id=int(config["owner_telegram_id"]),
            chat_id=int(config["chat_id"]),
            chat_title=str(config.get("chat_title") or config["chat_id"]),
            kind=str(config["kind"]),
            business_connection_id=config.get("business_connection_id"),
            lang=str(config.get("lang") or "ru"),
        )


async def notify_target(bot: Bot, target: TaskTarget, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> None:
    if target.kind == "group":
        try:
            await call_with_retry(lambda: bot.send_message(chat_id=target.chat_id, text=text, reply_markup=reply_markup), max_flood_wait=30)
        except SEND_ERRORS as exc:
            logger.info("notice not sent to the group %s: %s", target.chat_id, exc)
        return
    await notify_user(bot, target.owner_telegram_id, text, reply_markup=reply_markup)
