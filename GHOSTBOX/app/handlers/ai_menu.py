"""AI screen: provider, model, personal API key, creativity, answer length, test."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message
from app.handlers.states import AiInput
from app.i18n import t
from app.integrations.ai_provider import AIError
from app.keyboards.callbacks import AiCb, CatCb, NavCb
from app.keyboards.common import DANGER, PRIMARY, SUCCESS, back_button, btn, confirm_kb
from app.services.ai_service import CREATIVITY, LENGTHS
from app.ui.screen import Screen
from app.utils.crypto import SecretBoxError
from app.utils.formatting import h, truncate

logger = logging.getLogger(__name__)
router = Router(name="ai_menu")

MODEL_EXAMPLES = {
    "anthropic": "claude-opus-5-5",
    "openai": "gpt-5",
    "gemini": "gemini-3.5-flash-lite",
    "openai_compatible": "gpt-4o-mini",
}


def _next(options: list[str], current: str | None) -> str:
    if current not in options:
        return options[0]
    return options[(options.index(current) + 1) % len(options)]


def provider_label(lang: str, provider: str | None) -> str:
    return t(lang, f"ai.provider.{provider}") if provider else t(lang, "ai.provider_none")


async def ai_screen(services: Services, user: User, lang: str, notice: str | None = None) -> Screen:
    view = await services.ai.view(user.id)
    if view.key_state == "own":
        key = t(lang, "ai.key_own", masked=h(view.key_masked or ""))
    elif view.key_state == "shared":
        key = t(lang, "ai.key_shared")
    else:
        key = t(lang, "ai.key_none")
    parts = [t(lang, "ai.title")]
    if not services.config.ai_enabled and view.provider is None:
        parts.append(t(lang, "ai.not_configured"))
    parts.append(
        t(
            lang,
            "ai.body",
            provider=provider_label(lang, view.provider),
            model=h(view.model or "—"),
            key=key,
            creativity=t(lang, f"ai.creativity.{view.creativity}"),
            length=t(lang, f"ai.length.{view.length}"),
            requests=view.requests_today,
            tokens=view.tokens_today,
            limit_req=services.config.ai_daily_requests_per_user or "∞",
        )
    )
    if notice:
        parts.append(notice)

    buttons = []
    providers = services.ai.allowed_providers()
    if len(providers) > 1:  # one allowed provider: nothing to choose
        buttons.append([btn(t(lang, "ai.btn_provider", value=provider_label(lang, view.provider)), AiCb(action="provider").pack())])
    buttons.append([btn(t(lang, "ai.btn_model"), AiCb(action="model").pack())])
    buttons.append(
        [
            btn(t(lang, "ai.btn_creativity", value=t(lang, f"ai.creativity.{view.creativity}")), AiCb(action="creativity").pack()),
            btn(t(lang, "ai.btn_length", value=t(lang, f"ai.length.{view.length}")), AiCb(action="length").pack()),
        ]
    )
    if view.key_state == "own":
        buttons.append([btn(t(lang, "ai.btn_key_delete"), AiCb(action="key_delete").pack(), DANGER)])
    else:
        buttons.append([btn(t(lang, "ai.btn_key_set"), AiCb(action="key").pack())])
    buttons.append([btn(t(lang, "ai.btn_test"), AiCb(action="test").pack(), SUCCESS)])
    buttons.append([btn(t(lang, "cat.ai"), CatCb(cat="ai").pack(), PRIMARY)])
    buttons.append(
        [btn(t(lang, "ai.btn_reset_ctx"), AiCb(action="reset_ctx").pack()), btn(t(lang, "ai.btn_reset"), AiCb(action="reset").pack())]
    )
    buttons.append([back_button(lang, "main")])
    return Screen("ai_settings", "\n\n".join(parts), InlineKeyboardMarkup(inline_keyboard=buttons))


def _cancel_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[btn(t(lang, "btn.cancel"), AiCb(action="cancel").pack(), DANGER)]])


@router.callback_query(NavCb.filter(F.to == "ai"))
async def on_nav(callback: CallbackQuery, services: Services, user: User, lang: str, state: FSMContext) -> None:
    await state.clear()
    await services.ui.show(callback.from_user.id, lang, await ai_screen(services, user, lang), edit=menu_message(callback))
    await answer(callback)


@router.callback_query(AiCb.filter())
async def on_ai(callback: CallbackQuery, callback_data: AiCb, services: Services, user: User, lang: str, state: FSMContext) -> None:
    action = callback_data.action
    ai = services.ai
    edit = menu_message(callback)
    notice = None
    alert = None

    if action == "provider":
        providers = ai.allowed_providers()
        if not providers:
            await answer(callback)
            return
        view = await ai.view(user.id)
        await ai.set_provider(user.id, _next(providers, view.provider))
    elif action == "creativity":
        view = await ai.view(user.id)
        await ai.set_creativity(user.id, _next(list(CREATIVITY), view.creativity))
    elif action == "length":
        view = await ai.view(user.id)
        await ai.set_length(user.id, _next(list(LENGTHS), view.length))
    elif action in {"model", "key"}:
        view = await ai.view(user.id)
        if action == "key" and not services.secrets.available:
            await answer(callback, t(lang, "ai.key_no_encryption"), show_alert=True)
            return
        if action == "key" and view.provider is None:
            await answer(callback, t(lang, "ai.provider_none"), show_alert=True)
            return
        await state.set_state(AiInput.model if action == "model" else AiInput.api_key)
        if action == "model":
            text = t(lang, "ai.model_prompt", example=MODEL_EXAMPLES.get(view.provider or "", "model-name"))
        else:
            text = t(lang, "ai.key_prompt", provider=provider_label(lang, view.provider))
        message = await services.ui.show(callback.from_user.id, lang, Screen("ai_settings", text, _cancel_kb(lang)), edit=edit)
        if message is not None:
            await state.update_data(menu_id=message.message_id)
        await answer(callback)
        return
    elif action == "cancel":
        await state.clear()
    elif action == "key_delete":
        await ai.delete_api_key(user.id)
        await services.audit.log(user.id, "ai.key_deleted")
        notice = t(lang, "ai.key_deleted")
    elif action == "test":
        await answer(callback, t(lang, "ai.testing"))
        try:
            reply = await ai.generate(
                user.id,
                system="You are a health check. Reply in the user's language with one short sentence.",
                messages=[{"role": "user", "content": t(lang, "ai.test_prompt")}],
                max_chars=200,
                purpose="test",
            )
            view = await ai.view(user.id)
            notice = t(
                lang, "ai.test_ok", provider=provider_label(lang, view.provider), model=h(view.model or "—"), reply=h(truncate(reply, 200))
            )
        except AIError as exc:
            notice = "⚠️ " + t(lang, exc.key)
        await services.ui.show(callback.from_user.id, lang, await ai_screen(services, user, lang, notice), edit=edit)
        return
    elif action == "reset_ctx":
        services.context_cache.clear_owner(user.id)
        services.sokrat.reset_context(user.id)
        alert = t(lang, "ai.ctx_reset")
    elif action == "reset":
        screen = Screen(
            "ai_settings", t(lang, "ai.btn_reset") + "?", confirm_kb(lang, AiCb(action="reset_yes").pack(), NavCb(to="ai").pack())
        )
        await services.ui.show(callback.from_user.id, lang, screen, edit=edit)
        await answer(callback)
        return
    elif action == "reset_yes":
        await ai.reset(user.id)
        await services.audit.log(user.id, "ai.reset")
        notice = t(lang, "ai.reset_done")

    await services.ui.show(callback.from_user.id, lang, await ai_screen(services, user, lang, notice), edit=edit)
    await answer(callback, alert, show_alert=bool(alert))


async def _finish_input(message: Message, services: Services, user: User, lang: str, state: FSMContext, notice: str) -> None:
    data = await state.get_data()
    await state.clear()
    menu_id = data.get("menu_id")
    if menu_id:
        try:
            await services.bot.delete_message(message.chat.id, menu_id)
        except TelegramBadRequest:
            pass
    await services.ui.show(message.chat.id, lang, await ai_screen(services, user, lang, notice))


@router.message(AiInput.model, F.text)
async def on_model(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    value = (message.text or "").strip()
    if value.startswith("/"):
        return
    try:
        await services.ai.set_model(user.id, value)
    except ValueError:
        await message.answer(t(lang, "ai.model_invalid") + "\n" + t(lang, "ai.cancel_hint"))
        return
    await services.audit.log(user.id, "ai.model_set")
    await _finish_input(message, services, user, lang, state, t(lang, "ai.model_done", value=h(value)))


@router.message(AiInput.api_key)
async def on_api_key(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    value = (message.text or "").strip()
    # Remove the secret from the chat history first, whatever happens next.
    try:
        await message.delete()
    except TelegramBadRequest:
        logger.info("could not delete the message with an API key")
    if not value or value.startswith("/"):
        return
    try:
        masked = await services.ai.set_api_key(user.id, value)
    except SecretBoxError:
        await state.clear()
        await message.answer(t(lang, "ai.key_no_encryption"))
        return
    except ValueError:
        await message.answer(t(lang, "ai.key_invalid") + "\n" + t(lang, "ai.cancel_hint"))
        return
    await services.audit.log(user.id, "ai.key_saved")
    await _finish_input(message, services, user, lang, state, t(lang, "ai.key_saved", masked=h(masked)))
