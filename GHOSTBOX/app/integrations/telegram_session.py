"""Answers of Telegram that aiogram gives up on.

Its own error for them is not a Telegram error, so nobody would catch it, and its text is the whole answer:
people's messages would get into the log.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import ClientDecodeError, TelegramAPIError, TelegramServerError
from aiogram.methods import GetUpdates, Response, TelegramMethod
from aiogram.methods.base import TelegramType
from aiogram.types import Update
from pydantic import ValidationError

from app.integrations.telegram import patient_answers

logger = logging.getLogger(__name__)


class TelegramSession(AiohttpSession):
    def __init__(self, **options: Any) -> None:
        super().__init__(**options)
        self.middleware(patient_answers)

    def check_response(self, bot: Bot, method: TelegramMethod[TelegramType], status_code: int, content: str) -> Response[TelegramType]:
        try:
            return super().check_response(bot, method, status_code, content)
        except ClientDecodeError:
            pass
        try:
            answer = json.loads(content)
        except ValueError:
            answer = None
        if status_code >= 500 or not isinstance(answer, dict):
            # During an outage the servers in front of the Bot API answer with a web page.
            raise TelegramServerError(method=method, message=f"HTTP {status_code}, not an answer of the Bot API")
        if isinstance(method, GetUpdates) and isinstance(answer.get("result"), list):
            return Response(ok=True, result=[_read_update(bot, update) for update in answer["result"]])  # type: ignore[arg-type]
        # The request was carried out, only its result cannot be read: this error is not repeated, or it would be done twice.
        raise TelegramAPIError(method=method, message="this version of aiogram cannot read the answer")


def _read_update(bot: Bot, update: dict[str, Any]) -> Update:
    """Telegram gets new kinds of messages before aiogram knows them. Such an update is skipped.

    Otherwise the same updates would be asked for again and again, and the bot would be silent for everyone.
    """
    try:
        return Update.model_validate(update, context={"bot": bot})
    except ValidationError as exc:
        places = {".".join(map(str, error["loc"])) for error in exc.errors(include_input=False, include_context=False, include_url=False)}
        logger.error("update %s is skipped, this version of aiogram cannot read it: %s", update["update_id"], ", ".join(sorted(places)[:5]))
        return Update.model_validate({"update_id": update["update_id"]}, context={"bot": bot})  # its number is still confirmed
