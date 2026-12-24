"""`/admin`: statistics for the bot's owner (ADMIN_IDS). For anyone else the command does not exist."""

from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import BaseFilter, Command
from aiogram.types import CallbackQuery, Message

from app.container import Services
from app.handlers.common import answer, menu_message
from app.i18n import number, t
from app.integrations.telegram import SEND_ERRORS
from app.keyboards.callbacks import NavCb
from app.keyboards.common import PRIMARY, back_button, btn
from app.ui.screen import Screen
from app.utils.formatting import display_name, h, human_size, one_line, truncate

logger = logging.getLogger(__name__)


class IsAdmin(BaseFilter):
    async def __call__(self, event: Message | CallbackQuery, services: Services) -> bool:
        return event.from_user is not None and event.from_user.id in services.config.admin_ids


router = Router(name="admin")
router.message.filter(F.chat.type == "private", IsAdmin())
router.callback_query.filter(IsAdmin())


async def admin_screen(services: Services, bot: Bot, lang: str) -> Screen:
    stats = await services.admin_stats.collect()
    try:
        balance = number(lang, (await bot.get_my_star_balance()).amount)
    except TelegramAPIError as exc:
        logger.info("star balance is unavailable: %s", exc)
        balance = "?"
    top = "\n".join(f"<code>.{h(name)}</code>\t{number(lang, times)}" for name, times in stats.top)
    ai, ai_limit = number(lang, stats.ai_requests), services.config.ai_daily_requests_total
    text = t(
        lang,
        "admin.body",
        users=stats.users,
        new_today=stats.new_today,
        new_week=stats.new_week,
        connected=stats.connected,
        active_day=stats.active_day,
        active_week=stats.active_week,
        paid=stats.paid,
        trial=stats.trial,
        sub_today=stats.subscriptions.today,
        sub_month=stats.subscriptions.month,
        sub_total=stats.subscriptions.total,
        don_today=stats.donations.today,
        don_month=stats.donations.month,
        don_total=stats.donations.total,
        balance=balance,
        disk=round(services.maintenance.disk.percent()),
        media=human_size(stats.media_bytes, lang),
        messages=number(lang, stats.messages),
        ai=t(lang, "ai.of_limit", used=ai, limit=number(lang, ai_limit)) if ai_limit else ai,
        ai_users=stats.ai_users,
        top=top or "—",
        time=datetime.now(ZoneInfo(services.config.default_timezone)).strftime("%H:%M:%S"),
    )
    buttons = [
        [btn(t(lang, "admin.btn_refresh"), NavCb(to="admin").pack(), PRIMARY)],
        [
            btn(t(lang, "admin.btn_users"), NavCb(to="admin_users").pack()),
            btn(t(lang, "admin.btn_backup"), NavCb(to="admin_backup").pack()),
        ],
        [btn(t(lang, "admin.btn_restore"), NavCb(to="admin_restore").pack())],
        [back_button(lang, "main")],
    ]
    return Screen("admin", text, buttons)


async def users_screen(services: Services, lang: str) -> Screen:
    lines = []
    for user in await services.admin_stats.latest_users():
        name = one_line(truncate(display_name(user.name, user.last_name, user.username), 40))
        username = f" @{h(user.username)}" if user.username and user.name else ""
        link = " 🔗" if user.connected else ""
        lines.append(f"• <b>{name}</b>{username} — {user.joined:%d.%m}, {t(lang, f'admin.user_{user.status}')}{link}")
    parts = [t(lang, "admin.users_title"), "\n".join(lines) or "—", t(lang, "admin.users_note")]
    return Screen("admin", "\n\n".join(parts), [[back_button(lang, "admin")]])


@router.message(Command("admin"))
async def cmd_admin(message: Message, bot: Bot, services: Services, lang: str) -> None:
    await services.ui.show(message.chat.id, lang, await admin_screen(services, bot, lang))


@router.callback_query(NavCb.filter(F.to == "admin"))
async def on_admin(callback: CallbackQuery, bot: Bot, services: Services, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await admin_screen(services, bot, lang), edit=menu_message(callback))
    await answer(callback)


@router.callback_query(NavCb.filter(F.to == "admin_users"))
async def on_users(callback: CallbackQuery, services: Services, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await users_screen(services, lang), edit=menu_message(callback))
    await answer(callback)


@router.callback_query(NavCb.filter(F.to == "admin_backup"))
async def on_backup(callback: CallbackQuery, services: Services, lang: str) -> None:
    ok = await services.maintenance.backup()
    await answer(callback, t(lang, "admin.backup_done" if ok else "admin.backup_failed"), show_alert=not ok)


@router.callback_query(NavCb.filter(F.to == "admin_restore"))
async def on_restore(callback: CallbackQuery, bot: Bot, services: Services, lang: str) -> None:
    try:
        result = await services.payment_restore.run()
    except SEND_ERRORS as exc:
        logger.warning("star transactions are unavailable: %s", exc)
        await answer(callback, t(lang, "admin.restore_failed"), show_alert=True)
        return
    text = t(lang, "admin.restore_done", people=result.people, payments=result.payments)
    if result.gifts:
        text += "\n" + t(lang, "admin.restore_gifts", gifts=result.gifts)
    await answer(callback, text, show_alert=True)
    await services.ui.show(callback.from_user.id, lang, await admin_screen(services, bot, lang), edit=menu_message(callback))
