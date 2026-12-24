"""`.print` sent to the bot itself: pick the business chat that shows "typing…"."""

from __future__ import annotations

from aiogram import Router
from aiogram.types import CallbackQuery, Message

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message, start_refusal
from app.i18n import t
from app.keyboards.callbacks import NavCb, PrintCb
from app.keyboards.common import SUCCESS, back_button, btn, pager, rows
from app.services.notify import TaskTarget
from app.services.task_manager import TooManyTasks
from app.ui.screen import Row, Screen
from app.utils.formatting import h, truncate

router = Router(name="print_menu")
PER_PAGE = 8
MINUTE_CHOICES = (5, 15, 30, 60)


async def print_chooser(
    services: Services, chat_id: int, user: User, lang: str, minutes: int, page: int, edit: Message | None = None
) -> None:
    max_minutes = services.config.print_max_minutes
    minutes = max(1, min(minutes, max_minutes))
    if await services.business.active_for_user(user.id) is None:
        connect = btn(t(lang, "menu.business"), NavCb(to="business").pack(), SUCCESS)
        screen = Screen("automation", t(lang, "biz.not_connected"), [[connect], [back_button(lang, "main")]])
        await services.ui.show(chat_id, lang, screen, edit=edit)
        return
    chats, total = await services.business.list_chats(user.id, page, PER_PAGE)
    buttons: list[Row] = []
    if chats:
        choices = [
            btn(("✅ " if m == minutes else "") + t(lang, "print.btn_minutes", minutes=m), PrintCb(chat_id=0, page=page, minutes=m).pack())
            for m in sorted({m for m in MINUTE_CHOICES if m <= max_minutes} | {minutes})
        ]
        buttons += [t(lang, "print.group_minutes"), *rows(choices, 2), t(lang, "print.group_chats")]
    buttons += [
        [
            btn(
                ("" if chat.is_allowed else "🚫 ") + truncate(chat.chat_title or str(chat.chat_id), 40),
                PrintCb(chat_id=chat.chat_id, page=page, minutes=minutes).pack(),
                SUCCESS if chat.is_allowed else None,
            )
        ]
        for chat in chats
    ]
    buttons += pager(lang, page, total, PER_PAGE, lambda to: PrintCb(chat_id=0, page=to, minutes=minutes))
    buttons.append([back_button(lang, "main")])
    await services.ui.show(chat_id, lang, Screen("automation", t(lang, "print.choose" if chats else "print.no_chats"), buttons), edit=edit)


@router.callback_query(PrintCb.filter())
async def on_print(callback: CallbackQuery, callback_data: PrintCb, services: Services, user: User, lang: str) -> None:
    data = callback_data
    edit = menu_message(callback)
    if data.chat_id == 0:
        await print_chooser(services, callback.from_user.id, user, lang, data.minutes or 15, data.page, edit)
        await answer(callback)
        return
    problem = await start_refusal(services, user, lang, "print")
    if problem is not None:
        await answer(callback, problem, show_alert=True)
        return
    info = await services.business.active_for_user(user.id)
    if info is None:
        await answer(callback, t(lang, "dispatch.need_business"), show_alert=True)
        return
    if not info.can("can_reply"):
        await answer(callback, t(lang, "dispatch.need_reply_right"), show_alert=True)
        return
    chat = await services.business.get_chat(user.id, data.chat_id)  # only the user's own chats
    if chat is None:
        await answer(callback, t(lang, "err.not_found"), show_alert=True)
        return
    title = chat.chat_title or str(chat.chat_id)
    if not chat.is_allowed:
        await answer(callback, t(lang, "dispatch.chat_not_allowed", chat=h(title), name="print"), show_alert=True)
        return
    minutes = max(1, min(data.minutes or 15, services.config.print_max_minutes))
    target = TaskTarget(
        user_id=user.id,
        owner_telegram_id=user.telegram_id,
        chat_id=chat.chat_id,
        chat_title=title,
        kind="business",
        business_connection_id=info.connection_id,
        lang=lang,
    )
    try:
        _, replaced = await services.typing.start(target, minutes)
    except TooManyTasks:
        await answer(callback, t(lang, "spam.too_many_tasks", max=services.config.max_active_tasks_per_user), show_alert=True)
        return
    text = t(lang, "print.switched" if replaced else "print.started", chat=h(title), minutes=minutes)
    await services.ui.show(callback.from_user.id, lang, Screen("automation", text, [[back_button(lang, "main")]]), edit=edit)
    await answer(callback)
