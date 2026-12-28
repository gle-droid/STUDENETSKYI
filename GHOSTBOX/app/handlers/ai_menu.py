"""AI settings: provider, model, personal API key, creativity, answer length, test. The AI features themselves: `menu.py`."""

from __future__ import annotations

import logging
from hashlib import sha256

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message, start_refusal
from app.handlers.menu import requests_today
from app.handlers.states import AiInput
from app.i18n import number, t
from app.integrations.ai_provider import KEY_PAGES, AIAuthError, AIError, service_of
from app.keyboards.callbacks import AiCb, NavCb
from app.keyboards.common import PRIMARY, back_button, btn, confirm_row, pager, rows
from app.services.ai_service import CREATIVITY, LENGTHS
from app.ui.screen import Row, Screen
from app.utils.crypto import SecretBoxError
from app.utils.formatting import h, one_line, truncate
from app.utils.validators import is_valid_model_name

logger = logging.getLogger(__name__)
router = Router(name="ai_menu")

MODELS_ON_PAGE = 8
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
    if view.key_state == "own" and not view.model:
        parts.append(t(lang, "ai.no_model_yet"))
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


def services_screen(lang: str) -> Screen:
    buttons = [btn(t(lang, f"ai.provider.{name}"), AiCb(action="svc", value=name).pack()) for name in KEY_PAGES]
    return Screen("ai_settings", t(lang, "ai.services"), [*rows(buttons, 2), [btn(t(lang, "btn.cancel"), AiCb(action="cancel").pack())]])


def key_screen(lang: str, service: str) -> Screen:
    text = t(lang, "ai.key_howto", provider=t(lang, f"ai.provider.{service}"), about=t(lang, f"ai.about.{service}"))
    buttons: list[Row] = [
        [InlineKeyboardButton(text=t(lang, "ai.btn_key_get"), url=KEY_PAGES[service])],
        [btn(t(lang, "ai.btn_other_service"), AiCb(action="key").pack())],
        [btn(t(lang, "btn.cancel"), AiCb(action="cancel").pack())],
    ]
    return Screen("ai_settings", text, buttons)


def short(model: str) -> str:
    """For a button: its data has 64 bytes, and names of models are up to 128 characters long."""
    return sha256(model.encode()).hexdigest()[:16]


async def _models(services: Services, user: User) -> list[str]:
    try:
        return await services.ai.models(user.id)
    except AIError as exc:
        logger.info("no list of models for user %s: %s", user.id, type(exc).__name__)
        return []


async def models_screen(services: Services, user: User, lang: str, query: str = "", page: int = 0, notice: str = "") -> Screen:
    """The models of the person's own key; with `query` only those that have these words in their names."""
    view = await services.ai.view(user.id)
    models = [name for name in await _models(services, user) if all(word in name.lower() for word in query.lower().split())]
    page = min(page, max(0, (len(models) - 1) // MODELS_ON_PAGE))
    text = t(lang, "ai.models", provider=provider_label(lang, view.provider), total=len(models))
    if not models:
        text = t(lang, "ai.model_prompt", example=MODEL_EXAMPLES.get(view.provider or "", "model-name"))
    if query:
        text += "\n\n" + t(lang, "ai.models_found", query=h(query))
    if notice:
        text += "\n\n" + notice
    buttons: list[Row] = [
        [btn(truncate(("✅ " if name == view.model else "") + name, 60), AiCb(action="pick", value=short(name)).pack())]
        for name in models[page * MODELS_ON_PAGE : (page + 1) * MODELS_ON_PAGE]
    ]
    buttons += pager(lang, page, len(models), MODELS_ON_PAGE, lambda number: AiCb(action="models", value=str(number)))
    if query:
        buttons.append([btn(t(lang, "ai.btn_all_models"), AiCb(action="models").pack())])
    buttons.append([btn(t(lang, "btn.cancel"), AiCb(action="cancel").pack())])
    return Screen("ai_settings", text, buttons)


async def _choose(services: Services, user: User, lang: str, model: str) -> str | None:
    """None: the model answers and is chosen now. Otherwise the reason why it is not."""
    if not (await services.ai.view(user.id)).own_model:  # the key has been deleted since the list was shown
        return t(lang, "ai.model_own_key")
    try:
        await services.ai.try_model(user.id, model)
    except AIError as exc:
        return t(lang, "ai.model_refused", value=h(model), reason=t(lang, exc.key))
    await services.audit.log(user.id, "ai.model_set")
    return None


async def _ask(
    services: Services, callback: CallbackQuery, lang: str, state: FSMContext, waits_for: State | None, screen: Screen, **data: str
) -> None:
    """Show a question that may be answered with a message."""
    await state.set_state(waits_for)
    message = await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    if message is not None:
        await state.update_data(menu_id=message.message_id, **data)
    await answer(callback)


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
        await state.clear()
        screen = await models_screen(services, user, lang) if action == "model" else services_screen(lang)
        # A key sent before a service is chosen must not stay in the chat either.
        await _ask(services, callback, lang, state, AiInput.model if action == "model" else AiInput.api_key, screen)
        return
    elif action == "models":  # another page of the list, or all of it again
        query = (await state.get_data()).get("query", "") if callback_data.value else ""
        screen = await models_screen(services, user, lang, query, int(callback_data.value) if callback_data.value.isdecimal() else 0)
        await _ask(services, callback, lang, state, AiInput.model, screen, query=query)
        return
    elif action == "svc":
        if callback_data.value not in KEY_PAGES or not services.secrets.available:
            await answer(callback)
            return
        if problem := await start_refusal(services, user, lang):
            await answer(callback, problem, show_alert=True)
            return
        await _ask(services, callback, lang, state, AiInput.api_key, key_screen(lang, callback_data.value), service=callback_data.value)
        return
    elif action == "pick":
        model = next((name for name in await _models(services, user) if short(name) == callback_data.value), None)
        if model is None:  # an old message: the list is different now
            await _ask(services, callback, lang, state, AiInput.model, await models_screen(services, user, lang))
            return
        await answer(callback, t(lang, "ai.testing"))
        problem = await _choose(services, user, lang, model)
        if problem is not None:
            await _ask(services, callback, lang, state, AiInput.model, await models_screen(services, user, lang, notice=problem))
            return
        await state.clear()
        notice = t(lang, "ai.model_done", value=h(model))
        await services.ui.show(callback.from_user.id, lang, await ai_settings_screen(services, user, lang, notice), edit=edit)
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


async def _finish_input(message: Message, services: Services, lang: str, state: FSMContext, screen: Screen, **data: str) -> None:
    """The next screen instead of the one with the question."""
    menu_id = (await state.get_data()).get("menu_id")
    if menu_id:
        try:
            await services.bot.delete_message(message.chat.id, menu_id)
        except TelegramBadRequest:
            pass
    shown = await services.ui.show(message.chat.id, lang, screen)
    await state.update_data(menu_id=shown.message_id if shown is not None else None, **data)


@router.message(AiInput.model, F.text)
async def on_model(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    """The name of a model, or words to look for in the list."""
    value = one_line((message.text or "").strip())[:128]
    models = await _models(services, user)
    if value not in models:
        found = [name for name in models if all(word in name.lower() for word in value.lower().split())]
        if found:
            await _finish_input(message, services, lang, state, await models_screen(services, user, lang, value), query=value)
            return
    if not is_valid_model_name(value):
        await message.answer(t(lang, "ai.model_invalid") + "\n" + t(lang, "ai.cancel_hint"))
        return
    if problem := await _choose(services, user, lang, value):  # not in the list, but the service may know it
        await _finish_input(message, services, lang, state, await models_screen(services, user, lang, notice=problem), query="")
        return
    notice = t(lang, "ai.model_done", value=h(value))
    await _finish_input(message, services, lang, state, await ai_settings_screen(services, user, lang, notice))
    await state.clear()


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
    service = (await state.get_data()).get("service") or service_of(value)
    if service is None:
        await message.answer(t(lang, "ai.which_service") + "\n" + t(lang, "ai.cancel_hint"))
        return
    try:
        masked = await services.ai.connect(user.id, service, value)
    except SecretBoxError:
        await state.clear()
        await message.answer(t(lang, "ai.key_no_encryption"))
        return
    except ValueError:
        await message.answer(t(lang, "ai.key_invalid") + "\n" + t(lang, "ai.cancel_hint"))
        return
    except AIError as exc:
        reason = t(lang, "ai.key_refused" if isinstance(exc, AIAuthError) else "ai.key_not_checked", provider=provider_label(lang, service))
        await message.answer(reason + "\n" + t(lang, "ai.cancel_hint"))
        return
    await services.audit.log(user.id, "ai.key_saved")
    await state.set_state(AiInput.model)
    notice = t(lang, "ai.key_saved", masked=h(masked))
    await _finish_input(message, services, lang, state, await models_screen(services, user, lang, notice=notice), query="")
