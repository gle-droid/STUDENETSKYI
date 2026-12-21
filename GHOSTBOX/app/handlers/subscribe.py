"""The "subscribe to the channel" screen and its "I subscribed" button."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message
from app.i18n import t
from app.keyboards.callbacks import NavCb
from app.keyboards.common import SUCCESS, btn
from app.ui.screen import Screen

router = Router(name="subscribe")

CHECK = NavCb(to="sub_check").pack()


def subscribe_screen(services: Services, lang: str) -> Screen:
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t(lang, "sub.btn_open"), url=services.channel.url, style="primary")],
            [btn(t(lang, "sub.btn_check"), CHECK, SUCCESS)],
        ]
    )
    return Screen("subscribe", t(lang, "sub.body", url=services.channel.url), markup)


@router.callback_query(F.data == CHECK)
async def on_check(callback: CallbackQuery, services: Services, user: User, lang: str) -> None:
    if not await services.channel.allows(callback.from_user.id):
        await answer(callback, t(lang, "sub.not_found"), show_alert=True)
        return
    from app.handlers.menu import main_screen

    await answer(callback, t(lang, "sub.thanks"))
    pending = str((await services.settings.prefs(user.id)).get("start.pending") or "")
    if pending:
        await services.settings.set(user.id, "start.pending", "")
    notice = await services.growth.handle_start(user, pending, False) if pending else None
    if await services.pro.start_trial(user.id):
        await services.audit.log(user.id, "pro.trial")
    await services.ui.show(callback.from_user.id, lang, await main_screen(services, user, lang), edit=menu_message(callback))
    if notice:
        await callback.bot.send_message(callback.from_user.id, notice)
