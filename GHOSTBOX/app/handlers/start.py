"""/start, /menu, /simple, /help, /settings, /stop and /cancel in the DM with the bot."""

from __future__ import annotations

from dataclasses import replace

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.container import Services
from app.database.models import User
from app.handlers.menu import help_screen, main_screen
from app.i18n import count, t
from app.services.settings_service import Prefs

router = Router(name="start")
router.message.filter(F.chat.type == "private")


@router.message(CommandStart())
async def cmd_start(
    message: Message, command: CommandObject, services: Services, user: User, lang: str, state: FSMContext, user_created: bool
) -> None:
    await state.clear()
    if user_created:
        await services.audit.log(user.id, "user.registered")
    notice = await services.growth.handle_start(user, command.args, user_created)
    trial = await services.pro.start_trial(user.id)
    if trial:
        await services.audit.log(user.id, "pro.trial")
    screen = await main_screen(services, user, lang)
    if trial:
        days = count(lang, "day", services.config.pro_trial_days)
        screen = replace(screen, text=screen.text + "\n\n" + t(lang, "pro.trial_started", days=days))
    await services.ui.show(message.chat.id, lang, screen)
    if notice:
        await message.answer(notice)


@router.message(Command("menu"))
async def cmd_menu(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    await state.clear()
    await services.ui.show(message.chat.id, lang, await main_screen(services, user, lang))


@router.message(Command("simple"))
async def cmd_simple(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    """The ordinary menu for apps that cannot show the usual one, and back."""
    await state.clear()
    simple = await services.settings.toggle(user.id, "ui.simple")
    services.ui.simple[message.chat.id] = simple
    await message.answer(t(lang, "simple.on" if simple else "simple.off"))
    await services.ui.show(message.chat.id, lang, await main_screen(services, user, lang))


@router.message(Command("help"))
async def cmd_help(message: Message, services: Services, lang: str) -> None:
    await services.ui.show(message.chat.id, lang, help_screen(lang))


@router.message(Command("settings"))
async def cmd_settings(message: Message, services: Services, user: User, lang: str, prefs: Prefs, state: FSMContext) -> None:
    from app.handlers.settings import settings_screen

    await state.clear()
    await services.ui.show(message.chat.id, lang, await settings_screen(services, user, lang, prefs))


@router.message(Command("stop"))
async def cmd_stop(message: Message, services: Services, user: User, lang: str) -> None:
    handles = await services.tasks.cancel_where(user.id, status="cancelled")
    await services.audit.log(user.id, "stop", count=len(handles))
    await message.answer(t(lang, "stop.done", count=len(handles)) if handles else t(lang, "stop.none"))


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, lang: str, state: FSMContext) -> None:
    await state.clear()
    await message.answer(t(lang, "cancelled"))
