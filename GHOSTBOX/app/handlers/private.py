"""Everything else typed in the DM with the bot: dot-commands and the test mode of echo, Socrates, `.say` and `.mic`.

These commands sent to the bot itself turn on a test mode: the bot then repeats, answers or
remakes your own messages here, so you can try a feature before using it with people.
"""

from __future__ import annotations

import time

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.commands.dispatcher import DispatchResult
from app.commands.registry import ChatKind
from app.container import Services
from app.database.models import User
from app.handlers.common import answer, replace_text, start_refusal
from app.handlers.recordings import remake
from app.handlers.states import GhostInput
from app.i18n import t
from app.integrations.telegram import ChatSender
from app.keyboards.callbacks import GhostCb, SoundCb
from app.services.chat_modes import ECHO, GHOST, MIC, SAY, SOKRAT
from app.services.context_cache import CachedMessage
from app.services.ghost_service import ghost_origin
from app.services.notify import TaskTarget
from app.services.settings_service import Prefs
from app.utils.formatting import display_name
from app.utils.media import message_text

router = Router(name="private")
router.message.filter(F.chat.type == "private")


@router.message()
async def on_private_message(
    message: Message, bot: Bot, services: Services, user: User, prefs: Prefs, lang: str, state: FSMContext
) -> None:
    if message.text and message.text.startswith("."):
        result, _ = await services.dispatcher.dispatch(
            bot=bot, message=message, kind=ChatKind.PRIVATE, user=user, lang=lang, prefs=prefs, extra={"state": state}
        )
        if result is not DispatchResult.NOT_COMMAND:
            return
    if message.text and message.text.startswith("/"):
        await message.answer(t(lang, "private.hint"))
        return
    replied = message.reply_to_message
    if replied is not None and replied.from_user is not None and replied.from_user.id == bot.id:
        origin = ghost_origin(replied)
        if origin is not None:
            # A reply to a .ghost copy: send it into the original chat on the owner's behalf.
            if await state.get_state() == GhostInput.reply.state:
                await state.clear()
            problem = await start_refusal(services, user, lang, GHOST)
            sent, text = (False, problem) if problem else await services.ghost.reply_from_dm(user.id, origin, message, lang)
            await message.answer(text)
            if sent:
                await services.afk.owner_wrote(user.id, user.telegram_id, await services.settings.prefs(user.id), lang)
            return
    if await state.get_state() == GhostInput.reply.state:
        # «✍️ Ответить» was pressed: this message is the answer.
        data = await state.get_data()
        if data["until"] < time.time():
            await state.clear()
            await message.answer(t(lang, "ghost.reply_expired"))
            return
        problem = await start_refusal(services, user, lang, GHOST)  # Pro may have ended since the button was pressed
        if problem:
            await state.clear()
            await message.answer(problem)
            return
        origin = GhostCb(action="reply", chat_id=data["chat_id"], message_id=data["message_id"])
        sent, text = await services.ghost.reply_from_dm(user.id, origin, message, lang)
        if sent:
            await state.clear()
        await message.answer(text)
        if sent:
            await services.afk.owner_wrote(user.id, user.telegram_id, await services.settings.prefs(user.id), lang)
        return

    handled = False
    modes = [mode for mode in (ECHO, SOKRAT, SAY, MIC) if await services.modes.is_active(user.id, message.chat.id, mode)]
    if modes and (problem := await start_refusal(services, user, lang, modes[0])):
        await message.answer(problem)
        return
    if message.voice or message.video_note:
        handled = await remake(services, user, message, ChatSender(bot, message.chat.id, max_flood_wait=30), lang)
    if ECHO in modes:
        await services.echo.handle_incoming(user.id, ChatSender(bot, message.chat.id), message)
        handled = True
    text = message_text(message)
    if text and SOKRAT in modes:
        author = message.from_user
        cached = CachedMessage(
            message_id=message.message_id,
            sender_id=author.id if author else None,
            sender_name=display_name(author.first_name, author.last_name, author.username) if author else "?",
            is_owner=False,  # in test mode the user plays the other person
            text=text,
            ts=time.time(),
        )
        services.context_cache.add(user.id, message.chat.id, cached)
        target = TaskTarget(
            user_id=user.id,
            owner_telegram_id=user.telegram_id,
            chat_id=message.chat.id,
            chat_title="GHOSTBOX",
            kind=ChatKind.PRIVATE.value,
            business_connection_id=None,
            lang=lang,
        )
        services.sokrat.on_incoming(target, cached)
        handled = True
    if not handled:
        await message.answer(t(lang, "private.hint"))


@router.callback_query(SoundCb.filter())
async def on_sound_button(callback: CallbackQuery, callback_data: SoundCb, services: Services, user: User, lang: str) -> None:
    """Confirmation of `.sound clear`."""
    if callback_data.action == "clear":
        count = await services.sound.clear(user.id)
        text = t(lang, "sound.cleared", count=count)
    else:
        text = t(lang, "sound.clear_cancelled")
    await replace_text(callback, text)
    await answer(callback)


@router.callback_query()
async def on_unknown_button(callback: CallbackQuery, lang: str) -> None:
    """No handler wanted this press: a button of a removed feature or made-up data. Without an answer it would keep spinning."""
    await answer(callback, t(lang, "err.callback_expired"))
