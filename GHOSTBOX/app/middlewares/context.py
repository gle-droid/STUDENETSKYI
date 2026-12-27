"""Middlewares: for the bot's own chats (DM and group commands) and button presses, and one for every update."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from aiogram import BaseMiddleware
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.commands.parser import looks_like_command
from app.handlers.states import GhostInput
from app.i18n import t, telegram_language
from app.integrations.telegram import notify_user
from app.keyboards.callbacks import GhostCb, NavCb, SetCb
from app.services.growth_service import CODE_PREFIX, GIFT_PREFIX
from app.utils.recent import RecentDict

if TYPE_CHECKING:
    from app.container import Services
    from app.database.models import User

# Work without a subscription to the channel: its check, and the right to have one's own data deleted.
FREE_BUTTONS = {NavCb(to="sub_check").pack(), SetCb(key="wipe").pack(), SetCb(key="wipe", value="yes").pack()}

Handler = Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]]


class LastUpdateMiddleware(BaseMiddleware):
    """Remembers the update taken last: when the bot stops, everything up to it is confirmed to Telegram."""

    def __init__(self) -> None:
        self.id: int | None = None

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        self.id = event.update_id  # type: ignore[attr-defined]
        return await handler(event, data)


def _is_group_command(message: Message) -> bool:
    return message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP) and looks_like_command(message.text)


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


class LeaveInputMiddleware(BaseMiddleware):
    """A command or a button ends an open question ("send the time zone", "send your answer").

    Otherwise the next message, whatever it is about, would be taken for the answer: a dot-command for a time
    zone, or a note to the bot for a reply to somebody.
    """

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        state = data.get("raw_state")
        if state is not None and self._leaves(event, state):
            await data["state"].clear()
            data["raw_state"] = None
        return await handler(event, data)

    @staticmethod
    def _leaves(event: TelegramObject, state: str) -> bool:
        if isinstance(event, CallbackQuery):
            # Reading a message with 👁 while writing the answer to it changes nothing.
            return not (state == GhostInput.reply.state and (event.data or "").startswith(GhostCb.__prefix__ + ":"))
        return isinstance(event, Message) and bool(event.text) and (event.text.startswith("/") or looks_like_command(event.text))  # type: ignore[union-attr]


class ThrottleMiddleware(BaseMiddleware):
    """At most `limit` events per `window` seconds per user (DM messages, buttons and group commands)."""

    def __init__(self, limit: int = 8, window: float = 4.0) -> None:
        self.limit = limit
        self.window = window
        self._events: RecentDict[int, deque[float]] = RecentDict(50_000)
        self._warned: RecentDict[int, float] = RecentDict(50_000)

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
            text = t(telegram_language(user.language_code, data["services"].config.default_language), "err.throttled")
            if isinstance(event, CallbackQuery):
                await event.answer(text)
            elif not in_group and now - self._warned.get(user.id, 0) > self.window:
                self._warned[user.id] = now
                await event.answer(text)  # type: ignore[union-attr]
            return None
        window.append(now)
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
        ui = self.services.ui
        ui.simple[tg_user.id] = bool(prefs.get("ui.simple"))
        result = await handler(event, data)
        if ui.sent_rich.pop(tg_user.id, False) and not prefs.get("ui.simple_offered"):
            await self._offer_simple(user, tg_user.id, data["lang"])
        return result

    async def _offer_simple(self, user: User, chat_id: int, lang: str) -> None:
        """An old app shows a rich menu as "not supported". The bot cannot see that, so it tells everybody once."""
        await self.services.settings.set(user.id, "ui.simple_offered", True)
        await notify_user(self.services.bot, chat_id, t(lang, "simple.hint"))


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
        if isinstance(event, CallbackQuery) and event.data in FREE_BUTTONS:
            return await handler(event, data)
        if await gate.allows(tg_user.id, ask_again=True):
            return await handler(event, data)
        from app.handlers.common import answer, menu_message
        from app.handlers.subscribe import subscribe_screen

        lang = data.get("lang", "ru")
        if isinstance(event, Message) and event.text and event.text.startswith("/start "):
            # A referral, gift or promo code link opened before subscribing: remember it for after the check.
            payload = event.text.split(maxsplit=1)[1].strip()
            await self.services.growth.remember_referrer(data["user"], payload, bool(data.get("user_created")))
            if payload.startswith((GIFT_PREFIX, CODE_PREFIX)):
                try:
                    await self.services.settings.set(data["user"].id, "start.pending", payload)
                except ValueError:
                    pass
        screen = subscribe_screen(self.services, lang, known=not data.get("user_created"))
        if isinstance(event, CallbackQuery):
            await answer(event, t(lang, "sub.required_alert"), show_alert=True)
            await self.services.ui.show(tg_user.id, lang, screen, edit=menu_message(event))
        else:
            await self.services.ui.show(tg_user.id, lang, screen)
        return None
