"""Recipient consent for a large `.spam` in a private (Business) chat.

Above `SPAM_FREE_COUNT` messages GHOSTBOX needs the other person's permission for this chat.
They choose "once", "24 hours" or "7 days"; while it is valid no new request is sent. They can
revoke it at any moment (button or the word "стоп"/"stop"): the running spam stops at once.
The permission is stored per (owner, chat) in `chat_settings`, so it survives restarts.
"""

from __future__ import annotations

import logging
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from aiogram import Bot, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

from app.commands.context import CommandContext
from app.commands.errors import CommandError
from app.commands.implementations.common import target_of
from app.container import Services
from app.handlers.common import answer
from app.i18n import t
from app.integrations.telegram import notify_user
from app.keyboards.callbacks import SpamOkCb, SpamRevokeCb
from app.keyboards.common import DANGER, SUCCESS, btn
from app.services.notify import TaskTarget
from app.services.spam_service import TASK_TYPE
from app.utils.formatting import h

logger = logging.getLogger(__name__)
router = Router(name="spam_consent")

CONSENT = "spam_ok"  # chat mode key
REQUEST_TTL = 600.0  # seconds a request waits for an answer
CHOICES = {"once": None, "1d": 86400, "7d": 7 * 86400}
STOP_WORDS = {"стоп", "stop"}


@dataclass
class _Pending:
    target: TaskTarget
    text: str
    count: int
    interval: float
    partner_id: int
    message_id: int
    expires: float


_pending: dict[str, _Pending] = {}


def _cleanup() -> None:
    now = time.monotonic()
    for token in [k for k, v in _pending.items() if v.expires < now]:
        del _pending[token]


async def consent_state(services: Services, user_id: int, chat_id: int) -> dict | None:
    """The valid permission for this chat, or None (expired ones are cleared)."""
    enabled, config = await services.modes.get(user_id, chat_id, CONSENT)
    if not enabled:
        return None
    until = config.get("until")
    if until is not None and until <= time.time():
        await services.modes.set(user_id, chat_id, CONSENT, False, {})
        return None
    return config


async def use_consent(services: Services, user_id: int, chat_id: int) -> bool:
    """True if a large spam may start now; a one-time permission is consumed."""
    state = await consent_state(services, user_id, chat_id)
    if state is None:
        return False
    if state.get("once"):
        await services.modes.set(user_id, chat_id, CONSENT, False, {})
    return True


async def revoke(services: Services, bot: Bot, user_id: int, owner_telegram_id: int, chat_id: int, chat_title: str, lang: str) -> bool:
    """Drop the permission and stop a running spam in this chat. True if anything changed."""
    had = await consent_state(services, user_id, chat_id) is not None
    if had:
        await services.modes.set(user_id, chat_id, CONSENT, False, {})
    stopped = await services.tasks.cancel_where(user_id, chat_id, TASK_TYPE)
    if had or stopped:
        await services.audit.log(user_id, "spam.consent_revoked", chat_id=chat_id, stopped=len(stopped))
        await notify_user(bot, owner_telegram_id, t(lang, "spam.consent_revoked", chat=h(chat_title)))
    return bool(had or stopped)


def is_stop_word(text: str | None) -> bool:
    return bool(text) and text.strip().lower().strip("!.") in STOP_WORDS


async def ask_consent(ctx: CommandContext, text: str, count: int, interval: float) -> None:
    _cleanup()
    target = target_of(ctx)
    for item in _pending.values():
        if item.target.user_id == target.user_id and item.target.chat_id == target.chat_id:
            raise CommandError("spam.consent_pending")
    if ctx.connection is None or not ctx.connection.can("can_reply"):
        raise CommandError("dispatch.need_reply_right")
    token = secrets.token_urlsafe(8)
    owner = h(ctx.user.first_name or ctx.user.username or "?")

    def choice(key: str, style: str | None = SUCCESS):  # type: ignore[no-untyped-def]
        return btn(t(ctx.lang, f"spam.consent_{key}"), SpamOkCb(token=token, choice=key).pack(), style)

    markup = InlineKeyboardMarkup(inline_keyboard=[[choice("once"), choice("1d"), choice("7d")], [choice("no", DANGER)]])
    message = await ctx.bot.send_message(
        chat_id=ctx.chat_id,
        text=t(ctx.lang, "spam.consent_ask", owner=owner, count=count),
        reply_markup=markup,
        business_connection_id=ctx.connection.connection_id,
    )
    _pending[token] = _Pending(target, text, count, interval, ctx.chat_id, message.message_id, time.monotonic() + REQUEST_TTL)
    await ctx.reply(ctx.t("spam.consent_waiting", count=count))


async def _edit(bot: Bot, item: _Pending, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    try:
        await bot.edit_message_text(
            text=text,
            chat_id=item.partner_id,
            message_id=item.message_id,
            business_connection_id=item.target.business_connection_id,
            reply_markup=markup,
        )
    except TelegramAPIError as exc:
        logger.info("cannot update spam consent message: %s", exc)


@router.callback_query(SpamOkCb.filter())
async def on_consent(callback: CallbackQuery, callback_data: SpamOkCb, bot: Bot, services: Services) -> None:
    _cleanup()
    item = _pending.get(callback_data.token)
    lang = item.target.lang if item else "ru"
    if item is None:
        await answer(callback, t(lang, "spam.consent_expired"), show_alert=True)
        return
    if callback.from_user.id != item.partner_id:
        await answer(callback, t(lang, "spam.consent_not_you"), show_alert=True)
        return
    del _pending[callback_data.token]
    target = item.target
    if callback_data.choice not in CHOICES:
        await _edit(bot, item, t(lang, "spam.consent_refused_chat"))
        await notify_user(bot, target.owner_telegram_id, t(lang, "spam.consent_refused", chat=h(target.chat_title)))
        await answer(callback)
        return

    seconds = CHOICES[callback_data.choice]
    until = None if seconds is None else int(time.time()) + seconds
    await services.modes.set(target.user_id, target.chat_id, CONSENT, True, {"until": until, "once": seconds is None})
    await services.audit.log(target.user_id, "spam.consent_given", chat_id=target.chat_id, choice=callback_data.choice)
    if until is None:
        status = t(lang, "spam.consent_given_once", count=item.count)
    else:
        status = t(lang, "spam.consent_given_until", until=datetime.fromtimestamp(until, UTC).strftime("%d.%m %H:%M UTC"))
    revoke_kb = InlineKeyboardMarkup(
        inline_keyboard=[[btn(t(lang, "spam.consent_revoke"), SpamRevokeCb(user_id=target.user_id).pack(), DANGER)]]
    )
    await _edit(bot, item, status, revoke_kb)
    await answer(callback)

    from app.commands.implementations.automation import start_spam

    await use_consent(services, target.user_id, target.chat_id)  # consumes a one-time permission
    try:
        await start_spam(services, target, item.text, item.count, item.interval)
    except CommandError as exc:
        await notify_user(bot, target.owner_telegram_id, t(lang, exc.key, **exc.params))


@router.callback_query(SpamRevokeCb.filter())
async def on_revoke(callback: CallbackQuery, callback_data: SpamRevokeCb, bot: Bot, services: Services) -> None:
    # The chat of a Business conversation has the partner's id: only they hold this button's permission.
    owner = await services.users.get(callback_data.user_id)
    partner_id = callback.from_user.id
    if owner is None or partner_id == owner.telegram_id:
        await answer(callback, t("ru", "spam.consent_not_you"), show_alert=True)
        return
    prefs = await services.settings.prefs(owner.id)
    lang = services.settings.resolve_language(prefs, owner.language_code)
    title = " ".join(p for p in (callback.from_user.first_name, callback.from_user.last_name) if p) or str(partner_id)
    await revoke(services, bot, owner.id, owner.telegram_id, partner_id, title, lang)
    if callback.message is not None and callback.inline_message_id is None:
        try:
            await bot.edit_message_text(
                text=t(lang, "spam.consent_revoked_chat"),
                chat_id=partner_id,
                message_id=callback.message.message_id,
                business_connection_id=getattr(callback.message, "business_connection_id", None),
            )
        except TelegramAPIError as exc:
            logger.info("cannot update revoked consent message: %s", exc)
    await answer(callback, t(lang, "spam.consent_revoked_chat"))
