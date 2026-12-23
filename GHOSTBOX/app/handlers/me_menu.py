"""Buttons under the answers of `.me`: send one, write others, close."""

from __future__ import annotations

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery

from app.commands.errors import CommandError
from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message, replace_text, start_refusal
from app.i18n import t
from app.integrations.ai_provider import AIError
from app.integrations.telegram import notify_user
from app.keyboards.callbacks import MeCb
from app.services.me_service import marked
from app.utils.formatting import h

router = Router(name="me_menu")


@router.callback_query(MeCb.filter())
async def on_me_button(callback: CallbackQuery, callback_data: MeCb, services: Services, user: User, lang: str) -> None:
    message = menu_message(callback)
    variants = marked(message, "code") if message else []
    if message is None or not variants:
        await answer(callback, t(lang, "me.outdated"), show_alert=True)
        return
    if callback_data.action == "close":
        await replace_text(callback, t(lang, "me.closed"))
        await answer(callback)
        return
    problem = await start_refusal(services, user, lang, "me")
    if problem is None and callback_data.action == "send" and not 1 <= callback_data.number <= len(variants):
        problem = t(lang, "me.outdated")
    if problem is None and callback_data.action not in {"send", "more"}:
        problem = t(lang, "me.outdated")
    if problem is not None:
        await answer(callback, problem, show_alert=True)
        return
    if not services.me.claim(message):
        await answer(callback, t(lang, "me.busy"))
        return
    sent = False
    try:
        if callback_data.action == "send":
            text = variants[callback_data.number - 1]
            problem = await services.me.send(user.id, callback_data.chat_id, text, lang)
            sent = problem is None
            await answer(callback, problem or t(lang, "me.sent_short"), show_alert=not sent)
            if sent:
                await replace_text(callback, t(lang, "me.sent", text=h(text)))
            return
        await answer(callback, t(lang, "me.thinking"))  # the AI may need longer than Telegram waits for an answer
        wishes, names = marked(message, "italic"), marked(message, "bold")
        try:
            text, markup = await services.me.prepare(
                user.id,
                callback_data.chat_id,
                names[0] if names else "",
                lang,
                wishes[0] if wishes else "",
                callback_data.about,
            )
        except CommandError as exc:
            await notify_user(services.bot, user.telegram_id, t(lang, exc.key, **exc.params))
        except AIError as exc:
            await notify_user(services.bot, user.telegram_id, "⚠️ " + t(lang, exc.key))
        else:
            try:
                await message.edit_text(text, reply_markup=markup)
            except TelegramBadRequest:
                pass  # the same answers again, or the message is gone
    finally:
        if not sent:
            services.me.release(message)
