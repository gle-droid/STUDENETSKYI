"""Everything a command handler needs to know about where and by whom it was called."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, Message

from app.commands.parser import ParsedCommand
from app.commands.registry import ChatKind, CommandSpec
from app.database.models import User
from app.i18n import t
from app.integrations.telegram import ChatSender, notify_user
from app.utils.formatting import h

if TYPE_CHECKING:
    from app.container import Services
    from app.services.business_service import ConnectionInfo
    from app.services.settings_service import Prefs


@dataclass
class CommandContext:
    services: Services
    bot: Bot
    kind: ChatKind
    message: Message
    user: User  # GHOSTBOX user who issued the command (business owner in business chats)
    lang: str
    tz: str
    prefs: Prefs
    sender: ChatSender  # writes into the chat where the command was issued
    command: ParsedCommand
    spec: CommandSpec
    connection: ConnectionInfo | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def chat_id(self) -> int:
        return self.message.chat.id

    @property
    def chat_title(self) -> str:
        chat = self.message.chat
        name = chat.title or " ".join(p for p in (chat.first_name, chat.last_name) if p)
        return name or (f"@{chat.username}" if chat.username else str(chat.id))

    @property
    def is_business(self) -> bool:
        return self.kind is ChatKind.BUSINESS

    def t(self, key: str, /, **params: Any) -> str:
        return t(self.lang, key, **params)

    async def reply(self, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> Message | None:
        """Feedback for the caller (HTML).

        In business chats feedback goes to the owner's DM with the bot, so the chat
        partner never sees service messages.
        """
        if self.kind is ChatKind.BUSINESS:
            prefix = self.t("dispatch.from_chat", chat=h(self.chat_title))
            return await notify_user(self.bot, self.user.telegram_id, prefix + text, reply_markup=reply_markup)
        if self.kind is ChatKind.GROUP:
            # The command may be deleted by the time its result is ready.
            origin = self.message.as_reply_parameters(allow_sending_without_reply=True)
            return await self.message.answer(text, reply_parameters=origin, reply_markup=reply_markup)
        return await self.message.answer(text, reply_markup=reply_markup)

    async def reply_dm(self, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> Message | None:
        """Always send to the caller's DM with the bot."""
        return await notify_user(self.bot, self.user.telegram_id, text, reply_markup=reply_markup)
