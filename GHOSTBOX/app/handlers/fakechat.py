"""Step-by-step wizard for the joke chat picture (.fakechat). Works in the bot's DM only."""

from __future__ import annotations

import asyncio
import io
import logging
from datetime import datetime

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardMarkup, Message

from app.container import Services
from app.database.models import User
from app.handlers.common import answer
from app.handlers.states import FakechatWizard
from app.i18n import t
from app.keyboards.callbacks import FcCb
from app.keyboards.common import DANGER, PRIMARY, btn
from app.services.fakechat_service import MAX_AVATAR_BYTES, FakechatError, FakechatSpec, fill_times, parse_messages, validate_name
from app.ui.screen import Screen
from app.utils.formatting import h, to_local

logger = logging.getLogger(__name__)
router = Router(name="fakechat")
router.message.filter(F.chat.type == "private")


def _kb(lang: str, *rows: list) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[*rows, [btn(t(lang, "btn.cancel"), FcCb(action="cancel").pack(), DANGER)]])


async def _prompt(services: Services, chat_id: int, lang: str, state: FSMContext, text: str, markup: InlineKeyboardMarkup) -> None:
    """Replace the previous wizard prompt with a new one at the bottom of the chat."""
    data = await state.get_data()
    if data.get("prompt_id"):
        try:
            await services.bot.delete_message(chat_id, data["prompt_id"])
        except TelegramBadRequest:
            pass
    message = await services.ui.show(chat_id, lang, Screen("fakechat", text, markup))
    await state.update_data(prompt_id=message.message_id if message else None)


async def start_wizard(services: Services, chat_id: int, lang: str, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(FakechatWizard.name1)
    await _prompt(services, chat_id, lang, state, t(lang, "fakechat.name1"), _kb(lang))


async def _ask_avatar(services: Services, chat_id: int, lang: str, state: FSMContext, step: int) -> None:
    data = await state.get_data()
    name = data["name1"] if step == 1 else data["name2"]
    await state.set_state(FakechatWizard.avatar1 if step == 1 else FakechatWizard.avatar2)
    markup = _kb(lang, [btn(t(lang, "btn.skip"), FcCb(action="skip").pack(), PRIMARY)])
    await _prompt(services, chat_id, lang, state, t(lang, f"fakechat.avatar{step}", name=h(name)), markup)


async def _ask_theme(services: Services, chat_id: int, lang: str, state: FSMContext) -> None:
    await state.set_state(FakechatWizard.theme)
    markup = _kb(
        lang,
        [
            btn(t(lang, "fakechat.theme_dark"), FcCb(action="theme", value="dark").pack(), PRIMARY),
            btn(t(lang, "fakechat.theme_light"), FcCb(action="theme", value="light").pack(), PRIMARY),
        ],
    )
    await _prompt(services, chat_id, lang, state, t(lang, "fakechat.theme"), markup)


async def _ask_messages(services: Services, chat_id: int, lang: str, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(FakechatWizard.messages)
    text = t(lang, "fakechat.messages", name1=h(data["name1"]), name2=h(data["name2"]))
    await _prompt(services, chat_id, lang, state, text, _kb(lang))


@router.message(FakechatWizard.name1, F.text)
async def on_name1(message: Message, services: Services, lang: str, state: FSMContext) -> None:
    if (message.text or "").startswith("/"):
        return
    try:
        name = validate_name(message.text or "")
    except FakechatError as exc:
        await message.answer(t(lang, exc.key))
        return
    await state.update_data(name1=name)
    await state.set_state(FakechatWizard.name2)
    await _prompt(services, message.chat.id, lang, state, t(lang, "fakechat.name2"), _kb(lang))


@router.message(FakechatWizard.name2, F.text)
async def on_name2(message: Message, services: Services, lang: str, state: FSMContext) -> None:
    if (message.text or "").startswith("/"):
        return
    try:
        name = validate_name(message.text or "")
    except FakechatError as exc:
        await message.answer(t(lang, exc.key))
        return
    await state.update_data(name2=name)
    await _ask_avatar(services, message.chat.id, lang, state, 1)


@router.message(FakechatWizard.avatar1)
@router.message(FakechatWizard.avatar2)
async def on_avatar(message: Message, services: Services, lang: str, state: FSMContext) -> None:
    if (message.text or "").startswith("/"):
        return
    step = 1 if await state.get_state() == FakechatWizard.avatar1.state else 2
    if not message.photo:
        await message.answer(t(lang, "fakechat.avatar_invalid"))
        return
    photo = message.photo[-1]
    if photo.file_size and photo.file_size > MAX_AVATAR_BYTES:
        await message.answer(t(lang, "fakechat.avatar_invalid"))
        return
    # Only the file_id goes into the FSM storage; the bytes are fetched when rendering.
    await state.update_data(**{f"avatar{step}": photo.file_id})
    if step == 1:
        await _ask_avatar(services, message.chat.id, lang, state, 2)
    else:
        await _ask_theme(services, message.chat.id, lang, state)


@router.callback_query(FcCb.filter())
async def on_button(callback: CallbackQuery, callback_data: FcCb, services: Services, lang: str, state: FSMContext) -> None:
    current = await state.get_state()
    chat_id = callback.from_user.id
    if callback_data.action == "cancel":
        data = await state.get_data()
        await state.clear()
        if data.get("prompt_id"):
            try:
                await services.bot.delete_message(chat_id, data["prompt_id"])
            except TelegramBadRequest:
                pass
        await answer(callback, t(lang, "cancelled"))
        return
    if callback_data.action == "skip" and current in {FakechatWizard.avatar1.state, FakechatWizard.avatar2.state}:
        if current == FakechatWizard.avatar1.state:
            await _ask_avatar(services, chat_id, lang, state, 2)
        else:
            await _ask_theme(services, chat_id, lang, state)
    elif callback_data.action == "theme" and current == FakechatWizard.theme.state and callback_data.value in {"dark", "light"}:
        await state.update_data(theme=callback_data.value)
        await _ask_messages(services, chat_id, lang, state)
    else:
        await answer(callback, t(lang, "err.callback_expired"), show_alert=True)
        return
    await answer(callback)


async def _download(services: Services, file_id: str | None) -> bytes | None:
    if not file_id:
        return None
    try:
        buffer = io.BytesIO()
        await services.bot.download(file_id, destination=buffer)
        data = buffer.getvalue()
        return data if len(data) <= MAX_AVATAR_BYTES else None
    except Exception as exc:
        logger.info("avatar download failed: %s", exc)
        return None


@router.message(FakechatWizard.messages, F.text)
async def on_messages(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    raw = message.text or ""
    if raw.startswith("/"):
        return
    try:
        lines = parse_messages(raw)
    except FakechatError as exc:
        await message.answer(t(lang, exc.key, **exc.params))
        return
    data = await state.get_data()
    await state.clear()
    if data.get("prompt_id"):
        try:
            await services.bot.delete_message(message.chat.id, data["prompt_id"])
        except TelegramBadRequest:
            pass
    status = await message.answer(t(lang, "fakechat.rendering"))
    prefs = await services.settings.prefs(user.id)
    now = to_local(datetime.now().astimezone(), str(prefs.get("timezone")))
    spec = FakechatSpec(
        name1=data["name1"],
        name2=data["name2"],
        theme=data.get("theme", "dark"),
        avatar1=await _download(services, data.get("avatar1")),
        avatar2=await _download(services, data.get("avatar2")),
        messages=fill_times(lines, now),
        watermark=t(lang, "fakechat.watermark"),
    )
    try:
        png = await asyncio.to_thread(services.fakechat.render, spec)
    except Exception:
        logger.exception("fakechat render failed")
        await status.edit_text(t(lang, "fakechat.failed"))
        return
    await message.answer_photo(BufferedInputFile(png, filename="ghostbox-fakechat.png"), caption=t(lang, "fakechat.caption"))
    try:
        await status.delete()
    except TelegramBadRequest:
        pass
    await services.audit.log(user.id, "fakechat.rendered", messages=len(lines), theme=spec.theme)
