"""The "subscribe to the channel" screen and its "I subscribed" button."""

from __future__ import annotations

from dataclasses import replace

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message
from app.i18n import count, t
from app.keyboards.callbacks import NavCb, SetCb
from app.keyboards.common import PRIMARY, SUCCESS, btn
from app.ui.screen import Screen

router = Router(name="subscribe")

CHECK = NavCb(to="sub_check").pack()


def subscribe_buttons(services: Services, lang: str) -> list[list[InlineKeyboardButton]]:
    return [
        [InlineKeyboardButton(text=t(lang, "sub.btn_open"), url=services.channel.url, style=PRIMARY)],
        [btn(t(lang, "sub.btn_check"), CHECK, SUCCESS)],
    ]


def subscribe_screen(services: Services, lang: str, known: bool = False) -> Screen:
    """`known`: someone who has used the bot before and may want their data deleted instead of coming back."""
    buttons = subscribe_buttons(services, lang)
    if known:
        buttons.append([btn(t(lang, "privacy.btn_wipe"), SetCb(key="wipe").pack())])
    return Screen("subscribe", t(lang, "sub.body"), buttons)


@router.callback_query(F.data == CHECK)
async def on_check(callback: CallbackQuery, services: Services, user: User, lang: str) -> None:
    if not await services.channel.allows(callback.from_user.id, ask_again=True):
        await answer(callback, t(lang, "sub.not_found"), show_alert=True)
        return
    from app.handlers.menu import main_screen

    await answer(callback, t(lang, "sub.thanks"))
    pending = str((await services.settings.prefs(user.id)).get("start.pending") or "")
    if pending:
        await services.settings.set(user.id, "start.pending", "")
    notice = await services.growth.handle_start(user, pending, False) if pending else None
    trial = await services.pro.start_trial(user.id)
    screen = await main_screen(services, user, lang)
    if trial:
        await services.audit.log(user.id, "pro.trial")
        days = count(lang, "day", services.config.pro_trial_days)
        screen = replace(screen, text=screen.text + "\n\n" + t(lang, "pro.trial_started", days=days))
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    if notice:
        await callback.bot.send_message(callback.from_user.id, notice)
