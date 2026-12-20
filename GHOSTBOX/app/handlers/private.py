"""Everything else typed in the DM with the bot: dot-commands and echo/Socrates test mode.

`.echo` and `.sokrat` sent to the bot itself turn on a test mode: the bot then repeats or
answers your own messages here, so you can try a feature before using it with people.
"""

from __future__ import annotations

import time

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.commands.dispatcher import DispatchResult
from app.commands.registry import ChatKind
from app.container import Services
from app.database.models import User
from app.i18n import t
from app.integrations.telegram import ChatSender
from app.services.chat_modes import ECHO, SOKRAT
from app.services.context_cache import CachedMessage
from app.services.notify import TaskTarget
from app.services.settings_service import Prefs
from app.utils.formatting import display_name
from app.utils.media import message_text

router = Router(name="private")
router.message.filter(F.chat.type == "private")


@router.message()
async def on_private_message(
    message: Message, bot: Bot, services: Services, user: User, prefs: Prefs, lang: str, state: FSMContext
) -> None:
    if message.text and message.text.startswith("."):
        result, _ = await services.dispatcher.dispatch(
            bot=bot, message=message, kind=ChatKind.PRIVATE, user=user, lang=lang, prefs=prefs, extra={"state": state}
        )
        if result is not DispatchResult.NOT_COMMAND:
            return
    if message.text and message.text.startswith("/"):
        await message.answer(t(lang, "private.hint"))
        return

    handled = False
    if await services.modes.is_enabled(user.id, message.chat.id, ECHO):
        await services.echo.handle_incoming(user.id, ChatSender(bot, message.chat.id), message)
        handled = True
    text = message_text(message)
    if text and await services.modes.is_enabled(user.id, message.chat.id, SOKRAT):
        sender = message.from_user
        cached = CachedMessage(
            message_id=message.message_id,
            sender_id=sender.id if sender else None,
            sender_name=display_name(sender.first_name, sender.last_name, sender.username) if sender else "?",
            is_owner=False,  # in test mode the user plays the other person
            text=text,
            ts=time.time(),
        )
        services.context_cache.add(user.id, message.chat.id, cached)
        target = TaskTarget(
            user_id=user.id,
            owner_telegram_id=user.telegram_id,
            chat_id=message.chat.id,
            chat_title="GHOSTBOX",
            kind=ChatKind.PRIVATE.value,
            business_connection_id=None,
            lang=lang,
        )
        services.sokrat.on_incoming(target, cached)
        handled = True
    if not handled:
        await message.answer(t(lang, "private.hint"))
