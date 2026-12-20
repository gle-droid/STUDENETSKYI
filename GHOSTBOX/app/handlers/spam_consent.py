"""Consent of the recipient before a large `.spam` in a private (Business) chat.

Above `SPAM_FREE_COUNT` messages GHOSTBOX first asks the other person, in the chat itself,
whether they agree. Only that person can answer; without a "yes" nothing is sent.
"""

from __future__ import annotations

import logging
import secrets
import time
from dataclasses import dataclass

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
from app.keyboards.callbacks import SpamOkCb
from app.keyboards.common import DANGER, SUCCESS, btn
from app.services.notify import TaskTarget
from app.utils.formatting import h

logger = logging.getLogger(__name__)
router = Router(name="spam_consent")

CONSENT_TTL = 600.0  # seconds the request stays valid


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
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                btn(t(ctx.lang, "spam.consent_yes"), SpamOkCb(token=token, yes=True).pack(), SUCCESS),
                btn(t(ctx.lang, "spam.consent_no"), SpamOkCb(token=token, yes=False).pack(), DANGER),
            ]
        ]
    )
    message = await ctx.bot.send_message(
        chat_id=ctx.chat_id,
        text=t(ctx.lang, "spam.consent_ask", owner=owner, count=count),
        reply_markup=markup,
        business_connection_id=ctx.connection.connection_id,
    )
    _pending[token] = _Pending(target, text, count, interval, ctx.chat_id, message.message_id, time.monotonic() + CONSENT_TTL)
    await ctx.reply(ctx.t("spam.consent_waiting", count=count))


async def _close_request(bot: Bot, item: _Pending, text: str) -> None:
    try:
        await bot.edit_message_text(
            text=text,
            chat_id=item.partner_id,
            message_id=item.message_id,
            business_connection_id=item.target.business_connection_id,
        )
    except TelegramAPIError as exc:
        logger.info("cannot close spam consent message: %s", exc)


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
    if not callback_data.yes:
        await _close_request(bot, item, t(lang, "spam.consent_refused_chat"))
        await notify_user(bot, target.owner_telegram_id, t(lang, "spam.consent_refused", chat=h(target.chat_title)))
        await answer(callback)
        return
    await _close_request(bot, item, t(lang, "spam.consent_given_chat", count=item.count))
    await answer(callback)
    from app.commands.implementations.automation import start_spam

    try:
        await start_spam(services, target, item.text, item.count, item.interval)
    except CommandError as exc:
        await notify_user(bot, target.owner_telegram_id, t(lang, exc.key, **exc.params))
