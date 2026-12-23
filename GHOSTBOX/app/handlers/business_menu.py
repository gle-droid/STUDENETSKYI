"""Telegram Business status screen, connection guide and allowed chats."""

from __future__ import annotations

import math
import time
from datetime import UTC, datetime
from typing import Any

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from app.container import Services
from app.database.models import User
from app.handlers.common import answer, menu_message, replace_text, start_refusal
from app.handlers.states import GhostInput
from app.i18n import t
from app.keyboards.callbacks import ArcCb, ChatCb, GhostCb, NavCb
from app.keyboards.common import DANGER, PRIMARY, SUCCESS, back_button, btn, confirm_kb
from app.services.business_service import USED_RIGHTS
from app.services.chat_modes import ECHO, FEATURE_OF_MODE, GHOST, SOKRAT, VANISH
from app.services.ghost_service import REPLY_TTL, ghost_markup, ghost_prompt_markup
from app.services.settings_service import Prefs
from app.ui.screen import Screen
from app.ui.texts import feature_title
from app.utils.formatting import fmt_datetime, h, truncate

router = Router(name="business_menu")
PER_PAGE = 8


async def bot_username(services: Services) -> str:
    me = await services.bot.me()
    return me.username or "bot"


def rights_text(lang: str, rights: dict[str, bool]) -> str:
    lines = [t(lang, "biz.rights")]
    lines += [f"{'✅' if rights.get(key) else '❌'} {t(lang, f'right.{key}')}" for key in USED_RIGHTS]
    if not rights.get("can_reply"):
        lines += ["", t(lang, "biz.can_reply_note")]
    lines += ["", f"<i>{t(lang, 'biz.rights_hint')}</i>"]
    return "\n".join(lines)


async def business_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    tz = str(prefs.get("timezone"))
    row = await services.business.latest_for_user(user.id)
    parts = [t(lang, "biz.title")]
    buttons = []
    if row is None:
        parts += [t(lang, "biz.not_connected"), t(lang, "biz.why", bot_username=h(await bot_username(services)))]
        buttons.append([btn(t(lang, "biz.btn_check"), NavCb(to="biz_check").pack(), SUCCESS)])
    else:
        if row.is_enabled:
            parts.append(t(lang, "biz.connected", since=fmt_datetime(row.connected_at, tz)))
        else:
            parts.append(t(lang, "biz.disabled", since=fmt_datetime(row.disconnected_at or row.updated_at, tz)))
        parts.append(rights_text(lang, {k: bool(v) for k, v in (row.permissions or {}).items()}))
        buttons += [
            [btn(t(lang, "biz.btn_chats"), NavCb(to="chats").pack(), PRIMARY)],
            [btn(t(lang, "biz.btn_check"), NavCb(to="biz_check").pack())],
            [btn(t(lang, "biz.btn_howto"), NavCb(to="biz_howto").pack())],
        ]
    buttons.append([back_button(lang, "main")])
    return Screen("business", "\n\n".join(parts), InlineKeyboardMarkup(inline_keyboard=buttons))


async def howto_screen(services: Services, lang: str) -> Screen:
    text = t(lang, "biz.title") + "\n\n" + t(lang, "biz.why", bot_username=h(await bot_username(services)))
    markup = InlineKeyboardMarkup(
        inline_keyboard=[[btn(t(lang, "biz.btn_check"), NavCb(to="biz_check").pack(), SUCCESS)], [back_button(lang, "business")]]
    )
    return Screen("business", text, markup)


async def chats_screen(services: Services, user: User, lang: str, prefs: Prefs, page: int) -> Screen:
    chats, total = await services.business.list_chats(user.id, page, PER_PAGE)
    pages = max(1, math.ceil(total / PER_PAGE))
    mode = prefs.get("business.chat_mode")
    lines = [
        t(lang, "chats.title"),
        "",
        t(lang, "chats.mode_all" if mode == "all" else "chats.mode_whitelist"),
        "",
        t(lang, "chats.explain"),
    ]
    if not chats:
        lines += ["", t(lang, "chats.empty")]
    buttons = [
        [
            btn(
                t(
                    lang,
                    "chats.btn_open",
                    state="✅" if chat.is_allowed else "🚫",
                    title=h(truncate(chat.chat_title or str(chat.chat_id), 40)),
                ),
                ChatCb(action="open", chat_id=chat.chat_id, page=page).pack(),
            )
        ]
        for chat in chats
    ]
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(btn(t(lang, "btn.prev"), ChatCb(action="list", page=page - 1).pack()))
        nav.append(btn(t(lang, "chats.page", page=page + 1, pages=pages), ChatCb(action="list", page=page).pack()))
        if page + 1 < pages:
            nav.append(btn(t(lang, "btn.next"), ChatCb(action="list", page=page + 1).pack()))
        buttons.append(nav)
    if mode == "all":
        buttons.append([btn(t(lang, "chats.btn_mode_whitelist"), ChatCb(action="mode_wl", page=page).pack(), PRIMARY)])
    else:
        buttons.append([btn(t(lang, "chats.btn_mode_all"), ChatCb(action="mode_all", page=page).pack(), PRIMARY)])
    buttons.append([back_button(lang, "business")])
    return Screen("business", "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons))


def active_modes(services: Services, lang: str, prefs: Prefs, modes: dict[str, dict[str, Any]]) -> list[str]:
    """What is on in a chat, as readable lines: "🔇 Мут — до 12:30"."""
    lines = []
    for mode, config in modes.items():
        until = config.get("until")
        if isinstance(until, (int, float)) and until <= time.time():
            continue  # over: the row is cleaned up with the next message
        feature = services.registry.feature(FEATURE_OF_MODE.get(mode, mode))
        if feature is None:
            continue  # a mode of a feature that no longer exists
        title = h(t(lang, "chats.mode_vanish") if mode == VANISH else feature_title(lang, feature))
        if not prefs.feature_on(feature.key):
            title = t(lang, "chats.mode_paused", title=title)
        elif isinstance(until, (int, float)):
            when = fmt_datetime(datetime.fromtimestamp(until, UTC), str(prefs.get("timezone")))
            title = t(lang, "chats.mode_until", title=title, time=when)
        lines.append(title)
    return lines


async def chat_screen(services: Services, user: User, lang: str, chat_id: int, page: int) -> Screen | None:
    chat, count, modes = await services.business.chat_overview(user.id, chat_id)
    if chat is None:
        return None
    prefs = await services.settings.prefs(user.id)
    title = chat.chat_title or str(chat.chat_id)
    active = active_modes(services, lang, prefs, modes)
    text = t(
        lang,
        "chats.detail",
        title=h(title),
        chat_id=chat.chat_id,
        status=t(lang, "chats.allowed" if chat.is_allowed else "chats.blocked"),
        count=count,
        modes="\n".join(active) or t(lang, "chats.no_modes"),
    )
    buttons = [
        [
            btn(t(lang, "chats.btn_block"), ChatCb(action="block", chat_id=chat_id, page=page).pack(), DANGER)
            if chat.is_allowed
            else btn(t(lang, "chats.btn_allow"), ChatCb(action="allow", chat_id=chat_id, page=page).pack(), SUCCESS)
        ],
        [
            btn(
                t(lang, "chats.btn_echo", state=t(lang, "on" if ECHO in modes else "off")),
                ChatCb(action="echo", chat_id=chat_id, page=page).pack(),
            ),
            btn(
                t(lang, "chats.btn_sokrat", state=t(lang, "on" if SOKRAT in modes else "off")),
                ChatCb(action="sokrat", chat_id=chat_id, page=page).pack(),
            ),
        ],
        *([[btn(t(lang, "chats.btn_modes_off"), ChatCb(action="modes_off", chat_id=chat_id, page=page).pack(), DANGER)]] if active else []),
        [btn(t(lang, "chats.btn_archive"), ArcCb(action="opt", chat_id=chat_id).pack(), PRIMARY)],
        [btn(t(lang, "chats.btn_clear"), ChatCb(action="clear", chat_id=chat_id, page=page).pack(), DANGER)],
        [btn(t(lang, "btn.back"), ChatCb(action="list", page=page).pack(), DANGER)],
    ]
    return Screen("business", text, InlineKeyboardMarkup(inline_keyboard=buttons))


@router.callback_query(NavCb.filter(F.to.in_({"business", "biz_howto", "biz_check", "chats"})))
async def on_nav(callback: CallbackQuery, callback_data: NavCb, services: Services, user: User, lang: str, prefs: Prefs) -> None:
    notice = None
    if callback_data.to == "biz_check":
        row = await services.business.latest_for_user(user.id)
        if row is None:
            notice = t(lang, "biz.check_none")
        else:
            info = await services.business.refresh(row.connection_id)
            notice = t(lang, "biz.check_ok" if info is not None else "biz.check_failed")
        screen = await business_screen(services, user, lang, prefs)
    elif callback_data.to == "biz_howto":
        screen = await howto_screen(services, lang)
    elif callback_data.to == "chats":
        screen = await chats_screen(services, user, lang, prefs, 0)
    else:
        screen = await business_screen(services, user, lang, prefs)
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    await answer(callback, notice, show_alert=bool(notice))


@router.callback_query(ChatCb.filter())
async def on_chat(callback: CallbackQuery, callback_data: ChatCb, services: Services, user: User, lang: str, prefs: Prefs) -> None:
    action, chat_id, page = callback_data.action, callback_data.chat_id, callback_data.page
    business = services.business
    notice = None
    if action in {"mode_all", "mode_wl"}:
        await business.set_chat_mode(user.id, "all" if action == "mode_all" else "whitelist")
        if action == "mode_wl":  # every chat is forbidden until it is ticked again: nothing may keep running there
            for handle in services.tasks.find(user.id):
                if handle.business_connection_id is not None:
                    await services.tasks.cancel(handle.task_id)
        prefs = await services.settings.prefs(user.id)
        action = "list"
    if action == "list":
        screen = await chats_screen(services, user, lang, prefs, page)
        await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
        await answer(callback)
        return

    chat = await business.get_chat(user.id, chat_id)
    if chat is None:  # ownership check: only the user's own chats
        await answer(callback, t(lang, "err.not_found"), show_alert=True)
        return
    if action == "allow_now":  # button under "chat not allowed" notice
        await business.set_chat_allowed(user.id, chat_id, True)
        await services.audit.log(user.id, "chat.allowed", chat_id=chat_id, allowed=True)
        await replace_text(callback, t(lang, "dispatch.chat_allowed_now", chat=h(chat.chat_title or str(chat_id))))
        await answer(callback, t(lang, "chats.allowed_ok"))
        return
    if action in {"allow", "block"}:
        await business.set_chat_allowed(user.id, chat_id, action == "allow")
        await services.audit.log(user.id, "chat.allowed", chat_id=chat_id, allowed=action == "allow")
        if action == "block":
            await services.tasks.cancel_where(user.id, chat_id)
        notice = t(lang, "chats.allowed_ok" if action == "allow" else "chats.blocked_ok")
    elif action in {ECHO, SOKRAT}:
        service = services.echo if action == ECHO else services.sokrat
        title = h(chat.chat_title or str(chat_id))
        if await service.is_enabled(user.id, chat_id):
            await service.disable(user.id, chat_id)
            notice = t(lang, f"{action}.disabled", chat=title)
        else:
            problem = await start_refusal(services, user, lang, action)
            if problem is None and not chat.is_allowed:
                problem = t(lang, "chats.allow_first")
            if problem is None and action == SOKRAT and not await services.ai.is_available(user.id):
                problem = t(lang, "dispatch.need_ai")
            if problem is not None:
                await answer(callback, problem, show_alert=True)
                return
            await service.enable(user.id, chat_id)
            notice = t(lang, f"{action}.enabled", chat=title)
    elif action == "modes_off":
        notice = t(lang, "features.modes_off_done", count=await services.switch.modes_off(user.id, chat_id))
    elif action == "clear":
        screen = Screen(
            "business",
            t(lang, "chats.clear_confirm", chat=h(chat.chat_title or str(chat_id))),
            confirm_kb(
                lang,
                ChatCb(action="clear_yes", chat_id=chat_id, page=page).pack(),
                ChatCb(action="open", chat_id=chat_id, page=page).pack(),
            ),
        )
        await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
        await answer(callback)
        return
    elif action == "clear_yes":
        count = await services.privacy.clear_archive(user.id, chat_id)
        notice = t(lang, "chats.cleared", count=count)
    screen = await chat_screen(services, user, lang, chat_id, page)
    if screen is None:
        await answer(callback, t(lang, "err.not_found"), show_alert=True)
        return
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    await answer(callback, notice, show_alert=action == "clear_yes")


@router.callback_query(GhostCb.filter())
async def on_ghost_button(
    callback: CallbackQuery, callback_data: GhostCb, services: Services, user: User, lang: str, state: FSMContext
) -> None:
    """Buttons of a .ghost copy: «✍️ Ответить» (and its cancel) and «👁 Прочитать»."""
    if callback_data.action in {"reply", "read"}:
        problem = await start_refusal(services, user, lang, GHOST)
        if problem is not None:
            await answer(callback, problem, show_alert=True)
            return
    if callback_data.action == "reply":
        await state.clear()
        await state.set_state(GhostInput.reply)
        await state.update_data(chat_id=callback_data.chat_id, message_id=callback_data.message_id, until=time.time() + REPLY_TTL)
        if isinstance(callback.message, Message):
            markup = ghost_prompt_markup(lang, callback_data.chat_id, callback_data.message_id)
            await callback.message.reply(t(lang, "ghost.reply_prompt"), reply_markup=markup)
        await callback.answer()
        return
    if callback_data.action == "cancel":
        if await state.get_state() == GhostInput.reply.state:
            await state.clear()
        await replace_text(callback, t(lang, "ghost.reply_cancelled"))
        await answer(callback)
        return
    if callback_data.action != "read":
        await callback.answer(t(lang, "ghost.read_done"))
        return
    done, text = await services.ghost.mark_read(user.id, callback_data.chat_id, callback_data.message_id, lang)
    if done and isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(
                reply_markup=ghost_markup(lang, callback_data.chat_id, callback_data.message_id, read=True)
            )
        except TelegramAPIError:
            pass
    await answer(callback, text, show_alert=not done)
