"""AI settings: provider, model, personal API key, creativity, answer length, test. The AI features themselves: `menu.py`."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message, start_refusal
from app.handlers.menu import requests_today
from app.handlers.states import AiInput
from app.i18n import number, t
from app.integrations.ai_provider import AIAuthError, AIError
from app.keyboards.callbacks import AiCb, NavCb
from app.keyboards.common import PRIMARY, back_button, btn, confirm_row
from app.services.ai_service import CREATIVITY, LENGTHS
from app.ui.screen import Row, Screen
from app.utils.crypto import SecretBoxError
from app.utils.formatting import h, one_line, truncate

logger = logging.getLogger(__name__)
router = Router(name="ai_menu")

GEMINI_KEYS = "https://aistudio.google.com/apikey"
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


async def ai_settings_screen(services: Services, user: User, lang: str, notice: str | None = None) -> Screen:
    view = await services.ai.view(user.id)
    if view.key_state == "own":
        key = t(lang, "ai.key_own", masked=h(view.key_masked or ""))
    elif view.key_state == "shared":
        key = t(lang, "ai.key_shared")
    else:
        key = t(lang, "ai.key_none")
    parts = [
        t(lang, "ai.today", used=requests_today(lang, view)) if view.provider else t(lang, "ai.not_configured"),
        t(
            lang,
            "ai.body",
            provider=provider_label(lang, view.provider),
            model=h(view.model or "—"),
            key=key,
            tokens=number(lang, view.tokens_today),
        ),
    ]
    if view.provider:
        parts.insert(1, t(lang, "ai.spends"))
    if notice:
        parts.append(notice)

    buttons: list[Row] = [
        t(lang, "ai.group_style"),
        [btn(t(lang, "ai.btn_creativity", value=t(lang, f"ai.creativity.{view.creativity}")), AiCb(action="creativity").pack())],
        [btn(t(lang, "ai.btn_length", value=t(lang, f"ai.length.{view.length}")), AiCb(action="length").pack())],
        t(lang, "ai.group_access"),
    ]
    providers = services.ai.allowed_providers()
    if len(providers) > 1:  # one allowed provider: nothing to choose
        buttons.append([btn(t(lang, "ai.btn_provider", value=provider_label(lang, view.provider)), AiCb(action="provider").pack())])
    own_key = view.key_state == "own"
    model = [btn(t(lang, "ai.btn_model"), AiCb(action="model").pack())] if view.own_model else []
    if own_key:
        key_button = [btn(t(lang, "ai.btn_key_delete"), AiCb(action="key_delete").pack())]
    else:  # without the encryption key of the bot it cannot be kept
        key_button = [btn(t(lang, "ai.btn_key_set"), AiCb(action="key").pack())] if services.secrets.available else []
    if row := [*model, *key_button]:
        buttons.append(row)
    buttons += [
        [btn(t(lang, "ai.btn_test"), AiCb(action="test").pack(), PRIMARY)],
        [btn(t(lang, "ai.btn_reset_ctx"), AiCb(action="reset_ctx").pack())],
        [btn(t(lang, "ai.btn_reset"), AiCb(action="reset").pack())],
        [back_button(lang, "ai")],
    ]
    return Screen("ai_settings", "\n\n".join(parts), buttons)


@router.callback_query(NavCb.filter(F.to == "ai_settings"))
async def on_nav(callback: CallbackQuery, services: Services, user: User, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await ai_settings_screen(services, user, lang), edit=menu_message(callback))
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
        if action == "key" and (problem := await start_refusal(services, user, lang)):  # a key opens nothing without Pro
            await answer(callback, problem, show_alert=True)
            return
        if action == "key" and not services.secrets.available:
            await answer(callback, t(lang, "ai.key_no_encryption"), show_alert=True)
            return
        if action == "key" and view.provider is None:
            await answer(callback, t(lang, "ai.provider_none"), show_alert=True)
            return
        if action == "model" and not view.own_model:
            await answer(callback, t(lang, "ai.model_own_key"), show_alert=True)
            return
        await state.set_state(AiInput.model if action == "model" else AiInput.api_key)
        if action == "model":
            text = t(lang, "ai.model_prompt", example=MODEL_EXAMPLES.get(view.provider or "", "model-name"))
        else:
            text = t(lang, "ai.key_gemini" if view.provider == "gemini" else "ai.key_prompt", provider=provider_label(lang, view.provider))
        rows: list[Row] = [[btn(t(lang, "btn.cancel"), AiCb(action="cancel").pack())]]
        if action == "key" and view.provider == "gemini":
            rows.insert(0, [InlineKeyboardButton(text=t(lang, "ai.btn_key_get"), url=GEMINI_KEYS)])
        screen = Screen("ai_settings", text, rows)
        message = await services.ui.show(callback.from_user.id, lang, screen, edit=edit)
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
        problem = await start_refusal(services, user, lang)
        if problem is not None:
            await answer(callback, problem, show_alert=True)
            return
        await answer(callback, t(lang, "ai.testing"))
        try:
            reply = await ai.generate(
                user.id,
                system="You are a health check. Reply in the user's language with one short sentence.",
                messages=[{"role": "user", "content": t(lang, "ai.test_prompt")}],
                max_chars=200,
                purpose="test",
            )
            notice = t(lang, "ai.test_ok", reply=one_line(truncate(reply, 200)))
        except AIError as exc:
            notice = "⚠️ " + t(lang, exc.key)
        await services.ui.show(callback.from_user.id, lang, await ai_settings_screen(services, user, lang, notice), edit=edit)
        return
    elif action == "reset_ctx":
        services.context_cache.clear_owner(user.id)
        services.sokrat.reset_context(user.id)
        alert = t(lang, "ai.ctx_reset")
    elif action == "reset":
        yes, no = AiCb(action="reset_yes").pack(), NavCb(to="ai_settings").pack()
        confirm = confirm_row(t(lang, "btn.reset"), yes, t(lang, "btn.cancel"), no)
        screen = Screen("ai_settings", t(lang, "ai.reset_confirm"), [confirm])
        await services.ui.show(callback.from_user.id, lang, screen, edit=edit)
        await answer(callback)
        return
    elif action == "reset_yes":
        await ai.reset(user.id)
        await services.audit.log(user.id, "ai.reset")
        notice = t(lang, "ai.reset_done")

    await services.ui.show(callback.from_user.id, lang, await ai_settings_screen(services, user, lang, notice), edit=edit)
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
    await services.ui.show(message.chat.id, lang, await ai_settings_screen(services, user, lang, notice))


@router.message(AiInput.model, F.text)
async def on_model(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    value = (message.text or "").strip()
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
    if problem := await start_refusal(services, user, lang):  # Pro may have ended since the button was pressed
        await state.clear()
        await message.answer(problem)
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
    notice = t(lang, "ai.key_saved", masked=h(masked))
    try:  # a real request: a wrong key is found out now, not in the middle of a talk
        await services.ai.generate(
            user.id, system="Reply with one word.", messages=[{"role": "user", "content": "ok?"}], max_chars=50, purpose="key_test"
        )
    except AIAuthError:
        await services.ai.delete_api_key(user.id)
        await message.answer(t(lang, "ai.key_refused") + "\n" + t(lang, "ai.cancel_hint"))
        return
    except AIError as exc:  # the key may be right, only the AI is busy
        notice += "\n⚠️ " + t(lang, exc.key)
    await services.audit.log(user.id, "ai.key_saved")
    await _finish_input(message, services, user, lang, state, notice)
