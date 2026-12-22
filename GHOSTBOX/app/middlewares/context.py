"""Middlewares for the bot's own chats (DM and group commands) and button presses."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from aiogram import BaseMiddleware
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.i18n import t

if TYPE_CHECKING:
    from app.container import Services

Handler = Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]]


def _is_group_command(message: Message) -> bool:
    return message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP) and bool(message.text and message.text.startswith("."))


class AccessMiddleware(BaseMiddleware):
    """Private mode: with ALLOWED_USER_IDS set, only those users (and admins) may use the bot."""

    def __init__(self, services: Services) -> None:
        self.services = services

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        config = self.services.config
        if not config.allowed_user_ids:
            return await handler(event, data)
        user = getattr(event, "from_user", None)
        if user is not None and (user.id in config.allowed_user_ids or user.id in config.admin_ids):
            return await handler(event, data)
        lang = config.default_language
        if isinstance(event, CallbackQuery):
            await event.answer(t(lang, "err.access_denied"), show_alert=True)
        elif isinstance(event, Message) and event.chat.type == ChatType.PRIVATE:
            await event.answer(t(lang, "err.access_denied"))
        return None


class ThrottleMiddleware(BaseMiddleware):
    """At most `limit` events per `window` seconds per user (DM messages, buttons and group commands)."""

    def __init__(self, limit: int = 8, window: float = 4.0) -> None:
        self.limit = limit
        self.window = window
        self._events: dict[int, deque[float]] = {}
        self._warned: dict[int, float] = {}

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        user = getattr(event, "from_user", None)
        in_group = isinstance(event, Message) and event.chat.type != ChatType.PRIVATE
        if user is None or (in_group and not _is_group_command(event)):  # type: ignore[arg-type]
            return await handler(event, data)
        if isinstance(event, Message) and event.successful_payment is not None:
            return await handler(event, data)  # never drop a payment
        now = time.monotonic()
        window = self._events.setdefault(user.id, deque())
        while window and now - window[0] > self.window:
            window.popleft()
        if len(window) >= self.limit:
            if isinstance(event, CallbackQuery):
                await event.answer(t("ru", "err.throttled"))
            elif not in_group and now - self._warned.get(user.id, 0) > self.window:
                self._warned[user.id] = now
                await event.answer(t("ru", "err.throttled"))  # type: ignore[union-attr]
            return None
        window.append(now)
        if len(self._events) > 50_000:
            self._events.clear()
            self._warned.clear()
        return await handler(event, data)


class UserContextMiddleware(BaseMiddleware):
    """Registers the user and injects `user`, `prefs` and `lang` into handlers.

    Group messages that are not commands pass through without registering anyone: GHOSTBOX
    does not create accounts for every group member.
    """

    def __init__(self, services: Services) -> None:
        self.services = services

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        tg_user = getattr(event, "from_user", None)
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)
        if isinstance(event, Message) and event.chat.type != ChatType.PRIVATE and not _is_group_command(event):
            return await handler(event, data)
        user, created = await self.services.users.register(tg_user)
        prefs = await self.services.settings.prefs(user.id)
        data["user"] = user
        data["user_created"] = created
        data["prefs"] = prefs
        data["lang"] = self.services.settings.resolve_language(prefs, tg_user.language_code)
        return await handler(event, data)


class ChannelMiddleware(BaseMiddleware):
    """Required channel: in the DM with the bot (messages and buttons) show the subscribe screen first.

    Commands in Business chats and groups are checked by the command dispatcher.
    """

    def __init__(self, services: Services) -> None:
        self.services = services

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        gate = self.services.channel
        tg_user = getattr(event, "from_user", None)
        if not gate.enabled or tg_user is None or tg_user.is_bot or "user" not in data:
            return await handler(event, data)
        if isinstance(event, Message) and (event.chat.type != ChatType.PRIVATE or event.successful_payment is not None):
            return await handler(event, data)
        if isinstance(event, CallbackQuery) and event.data == "n:sub_check":
            return await handler(event, data)
        if await gate.allows(tg_user.id):
            return await handler(event, data)
        from app.handlers.common import answer, menu_message
        from app.handlers.subscribe import subscribe_screen

        lang = data.get("lang", "ru")
        if isinstance(event, Message) and event.text and event.text.startswith("/start "):
            # A referral or gift link opened before subscribing: remember it for after the check.
            payload = event.text.split(maxsplit=1)[1].strip()
            await self.services.growth.remember_referrer(data["user"], payload, bool(data.get("user_created")))
            if payload.startswith("gift_"):
                try:
                    await self.services.settings.set(data["user"].id, "start.pending", payload)
                except ValueError:
                    pass
        screen = subscribe_screen(self.services, lang)
        if isinstance(event, CallbackQuery):
            await answer(event, t(lang, "sub.required_alert"), show_alert=True)
            await self.services.ui.show(tg_user.id, lang, screen, edit=menu_message(event))
        else:
            await self.services.ui.show(tg_user.id, lang, screen)
        return None
