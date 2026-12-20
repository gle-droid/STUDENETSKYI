"""Group chats: dot-commands (.mute, .spam, .roast, .bull, .help …) and the member cache.

For dot-commands to reach the bot in a group, the bot must be an administrator or have
privacy mode disabled in @BotFather (privacy mode only delivers /commands and replies).
"""

from __future__ import annotations

import time

from aiogram import Bot, F, Router
from aiogram.types import Message

from app.commands.registry import ChatKind
from app.container import Services
from app.database.models import User
from app.services.context_cache import GROUP_OWNER_KEY, CachedMessage
from app.services.settings_service import Prefs
from app.utils.formatting import display_name
from app.utils.media import message_text

router = Router(name="groups")
router.message.filter(F.chat.type.in_({"group", "supergroup"}))


@router.message()
async def on_group_message(
    message: Message,
    bot: Bot,
    services: Services,
    user: User | None = None,
    prefs: Prefs | None = None,
    lang: str | None = None,
) -> None:
    sender = message.from_user
    if sender is None or sender.is_bot or message.sender_chat is not None:
        return  # channels / anonymous admins cannot run commands
    await services.moderation.remember_member(message.chat.id, sender)
    text = message_text(message)
    if text and not text.startswith("."):
        # Short in-memory context for `.roast` in reply to someone (never written to disk).
        services.context_cache.add(
            GROUP_OWNER_KEY,
            message.chat.id,
            CachedMessage(
                message_id=message.message_id,
                sender_id=sender.id,
                sender_name=display_name(sender.first_name, sender.last_name, sender.username),
                is_owner=False,
                text=text,
                ts=time.time(),
            ),
        )
        return
    if user is None or prefs is None or lang is None or not message.text:
        return
    await services.dispatcher.dispatch(bot=bot, message=message, kind=ChatKind.GROUP, user=user, lang=lang, prefs=prefs)
