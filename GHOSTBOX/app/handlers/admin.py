"""`/admin`: statistics for the bot's owner (ADMIN_IDS). For anyone else the command does not exist."""

from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message

from app.container import Services
from app.database.models import PromoCode
from app.handlers.common import answer, menu_message
from app.handlers.states import CodeInput
from app.i18n import count, number, t
from app.integrations.telegram import SEND_ERRORS
from app.keyboards.callbacks import CodeCb, NavCb
from app.keyboards.common import DANGER, PRIMARY, back_button, btn, confirm_row, rows
from app.services.growth_service import CODE_RE, MAX_CODE_DAYS, MAX_CODE_USES, share_url
from app.ui.screen import Screen
from app.utils.formatting import display_name, h, human_size, one_line, truncate
from app.utils.validators import parse_int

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
        [btn(t(lang, "codes.btn"), NavCb(to="admin_codes").pack())],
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


# ---------------------------------------------------------------------- promo codes
async def codes_screen(services: Services, lang: str) -> Screen:
    codes = await services.growth.codes()
    lines = [f"<code>{h(code.code)}</code>\t{_gives(lang, code)}\t{_used(lang, code)}" for code in codes]
    text = t(lang, "codes.title") + "\n\n" + ("\n".join(lines) or t(lang, "codes.none"))
    buttons = rows([btn(code.code, CodeCb(action="show", code_id=code.id).pack()) for code in codes], 2)
    new = [btn(t(lang, "codes.btn_new"), NavCb(to="admin_code_new").pack(), PRIMARY)]
    return Screen("admin", text, [new, *buttons, [back_button(lang, "admin")]])


def _gives(lang: str, code: PromoCode) -> str:
    return f"+{count(lang, 'day', code.days)}"


def _used(lang: str, code: PromoCode) -> str:
    return t(lang, "codes.used", uses=number(lang, code.uses), max=number(lang, code.max_uses))


def code_screen(services: Services, lang: str, code: PromoCode) -> Screen:
    link = services.growth.code_link(code.code)
    note = f"<code>{h(link)}</code>" if link else t(lang, "codes.no_link")
    text = t(lang, "codes.card", code=h(code.code), gives=_gives(lang, code), used=_used(lang, code)) + "\n\n" + note
    buttons = [
        [btn(t(lang, "codes.btn_delete"), CodeCb(action="delete", code_id=code.id).pack(), DANGER)],
        [back_button(lang, "admin_codes")],
    ]
    if link:
        share = share_url(link, t(lang, "codes.share_text", days=count(lang, "day", code.days)))
        buttons.insert(0, [InlineKeyboardButton(text=t(lang, "ref.btn_share"), url=share, style=PRIMARY)])
    return Screen("admin", text, buttons)


@router.callback_query(NavCb.filter(F.to == "admin_codes"))
async def on_codes(callback: CallbackQuery, services: Services, lang: str) -> None:
    await services.ui.show(callback.from_user.id, lang, await codes_screen(services, lang), edit=menu_message(callback))
    await answer(callback)


@router.callback_query(NavCb.filter(F.to == "admin_code_new"))
async def on_new_code(callback: CallbackQuery, services: Services, lang: str, state: FSMContext) -> None:
    if await services.growth.codes_full():
        await answer(callback, t(lang, "codes.full"), show_alert=True)
        return
    screen = Screen("admin", t(lang, "codes.prompt", days=MAX_CODE_DAYS), [[back_button(lang, "admin_codes")]])
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    await state.set_state(CodeInput.new)
    await answer(callback)


@router.message(CodeInput.new, F.text)
async def on_new_code_typed(message: Message, services: Services, lang: str, state: FSMContext) -> None:
    parts = (message.text or "").upper().split()
    days = parse_int(parts[1], 1, MAX_CODE_DAYS) if len(parts) == 3 else None
    max_uses = parse_int(parts[2], 1, MAX_CODE_USES) if len(parts) == 3 else None
    if days is None or max_uses is None or not CODE_RE.fullmatch(parts[0]):
        await message.answer(t(lang, "codes.invalid"))
        return
    code = await services.growth.create_code(parts[0], days, max_uses)
    if code is None:
        await message.answer(t(lang, "codes.exists"))
        return
    await state.clear()
    await services.ui.show(message.chat.id, lang, code_screen(services, lang, code))


@router.callback_query(CodeCb.filter())
async def on_code_button(callback: CallbackQuery, callback_data: CodeCb, services: Services, lang: str) -> None:
    code = await services.growth.code(callback_data.code_id)
    notice = None
    if code is None:
        screen = await codes_screen(services, lang)
    elif callback_data.action == "delete":
        yes, no = (CodeCb(action=action, code_id=code.id).pack() for action in ("delete_yes", "show"))
        row = confirm_row(t(lang, "btn.delete"), yes, t(lang, "btn.cancel"), no)
        screen = Screen("admin", t(lang, "codes.delete_confirm", code=h(code.code)), [row])
    elif callback_data.action == "delete_yes":
        await services.growth.delete_code(code.id)
        screen, notice = await codes_screen(services, lang), t(lang, "codes.deleted")
    else:
        screen = code_screen(services, lang, code)
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    await answer(callback, notice)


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
