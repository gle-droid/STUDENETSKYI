"""Telegram Business status screen, connection guide and allowed chats."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.container import Services
from app.database.models import Chat, User
from app.handlers.common import answer, menu_message, replace_text, start_refusal
from app.handlers.states import GhostInput
from app.i18n import count, number, t
from app.integrations.telegram import notify_user
from app.keyboards.callbacks import ArcCb, ChatCb, GhostCb, NavCb, SetCb
from app.keyboards.common import DANGER, PRIMARY, SUCCESS, back_button, btn, confirm_row, pager, toggle
from app.services.business_service import USED_RIGHTS
from app.services.chat_modes import BURN, ECHO, FEATURE_OF_MODE, GHOST, SOKRAT, VANISH
from app.services.ghost_service import REPLY_TTL, ghost_markup, ghost_prompt_markup
from app.services.one_mode_tip import answering_modes, tip
from app.services.settings_service import Prefs
from app.ui.screen import Screen
from app.ui.texts import catch_done, feature_title
from app.utils.formatting import fmt_datetime, h, one_line, truncate

router = Router(name="business_menu")
PER_PAGE = 8


def rights_text(lang: str, rights: dict[str, bool]) -> str:
    lines = [t(lang, "biz.rights")]
    lines += [f"{t(lang, f'right.{key}')}\t{'✅' if rights.get(key) else '❌'}" for key in USED_RIGHTS]
    if not rights.get("can_reply"):
        lines += ["", t(lang, "biz.can_reply_note")]
    lines += ["", f"<i>{t(lang, 'biz.rights_hint')}</i>"]
    return "\n".join(lines)


async def howto_text(services: Services, lang: str) -> str:
    me = await services.bot.me()
    return t(lang, "biz.howto", bot_username=h(me.username or "bot"))


async def business_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    tz = str(prefs.get("timezone"))
    row = await services.business.latest_for_user(user.id)
    if row is not None and row.is_enabled:
        parts = [
            t(lang, "biz.connected", since=fmt_datetime(row.connected_at, tz)),
            rights_text(lang, {k: bool(v) for k, v in (row.permissions or {}).items()}),
        ]
        buttons = [
            [btn(t(lang, "biz.btn_chats"), NavCb(to="chats").pack(), PRIMARY)],
            [btn(t(lang, "biz.btn_check"), NavCb(to="biz_check").pack())],
        ]
    else:
        if row is None:
            parts = [t(lang, "biz.not_connected")]
        else:
            parts = [
                t(lang, "biz.disabled", since=fmt_datetime(row.disconnected_at or row.updated_at, tz)),
                t(lang, "biz.howto_title"),
            ]
        parts.append(await howto_text(services, lang))
        buttons = [[btn(t(lang, "biz.btn_check"), NavCb(to="biz_check").pack(), SUCCESS)]]
    return Screen("business", "\n\n".join(parts), [*buttons, [back_button(lang, "main")]])


async def howto_screen(services: Services, lang: str) -> Screen:
    text = t(lang, "biz.howto_title") + "\n\n" + await howto_text(services, lang)
    check = btn(t(lang, "biz.btn_check"), NavCb(to="biz_check").pack(), SUCCESS)
    return Screen("business", text, [[check], [back_button(lang, "business")]])


def chat_title(chat: Chat) -> str:
    return chat.chat_title or str(chat.chat_id)


async def chats_screen(services: Services, user: User, lang: str, prefs: Prefs, page: int = 0) -> Screen:
    chats, total = await services.business.list_chats(user.id, page, PER_PAGE)
    everywhere = prefs.get("business.chat_mode") == "all"
    text = t(lang, "chats.mode_all" if everywhere else "chats.mode_whitelist") + "\n\n"
    text += t(lang, "chats.explain" if chats else "chats.empty")
    buttons = [
        [
            btn(
                t(lang, "chats.btn_open", state="✅" if chat.is_allowed else "🚫", title=truncate(chat_title(chat), 40)),
                ChatCb(action="open", chat_id=chat.chat_id, page=page).pack(),
            )
        ]
        for chat in chats
    ]
    buttons += pager(lang, page, total, PER_PAGE, lambda to: ChatCb(action="list", page=to))
    label, action = ("chats.btn_mode_whitelist", "mode_wl") if everywhere else ("chats.btn_mode_all", "mode_all")
    buttons.append([btn(t(lang, label), ChatCb(action=action, page=page).pack(), PRIMARY)])
    if chats:
        buttons.append([btn(t(lang, "features.btn_modes_off"), SetCb(key="modes_off").pack())])
    buttons.append([back_button(lang, "business")])
    return Screen("business", text, buttons)


def active_modes(services: Services, lang: str, prefs: Prefs, modes: dict[str, dict[str, Any]]) -> list[str]:
    """What is on in a chat, as rows of a table: "🔇 Мут", "до 12:30"."""
    lines = []
    for mode, config in modes.items():
        if mode == BURN:
            continue  # single messages, nothing to switch off
        until = config.get("until")
        if isinstance(until, (int, float)) and until <= time.time():
            continue  # over: the row is cleaned up with the next message
        feature = services.registry.feature(FEATURE_OF_MODE.get(mode, mode))
        if feature is None:
            continue  # a mode of a feature that no longer exists
        title = t(lang, "chats.mode_vanish") if mode == VANISH else feature_title(lang, feature)
        if not prefs.feature_on(feature.key):
            state = t(lang, "chats.mode_paused")
        elif isinstance(until, (int, float)):
            state = t(lang, "chats.mode_until", time=fmt_datetime(datetime.fromtimestamp(until, UTC), str(prefs.get("timezone"))))
        else:
            state = "✅"
        lines.append(f"{title}\t{state}")
    return lines


async def chat_screen(services: Services, user: User, lang: str, chat_id: int, page: int) -> Screen | None:
    chat, stored, modes = await services.business.chat_overview(user.id, chat_id)
    if chat is None:
        return None
    prefs = await services.settings.prefs(user.id)
    active = active_modes(services, lang, prefs, modes)
    text = t(
        lang,
        "chats.detail",
        title=one_line(chat_title(chat)),
        chat_id=chat.chat_id,
        status=t(lang, "chats.allowed" if chat.is_allowed else "chats.blocked"),
        count=number(lang, stored),
    )
    text += "\n\n" + t(lang, "chats.modes", modes="\n".join(active)) if active else "\n" + t(lang, "chats.no_modes")

    def act(action: str) -> str:
        return ChatCb(action=action, chat_id=chat_id, page=page).pack()

    block, allow = btn(t(lang, "chats.btn_block"), act("block"), DANGER), btn(t(lang, "chats.btn_allow"), act("allow"), SUCCESS)
    buttons = [
        [block if chat.is_allowed else allow],
        [toggle(t(lang, "feat.echo.title"), ECHO in modes, act(ECHO)), toggle(t(lang, "feat.sokrat.title"), SOKRAT in modes, act(SOKRAT))],
        *([[btn(t(lang, "chats.btn_modes_off"), act("modes_off"))]] if active else []),
        [btn(t(lang, "chats.btn_archive"), ArcCb(action="opt", chat_id=chat_id).pack(), PRIMARY)],
        [btn(t(lang, "chats.btn_clear"), act("clear"))],
        [back_button(lang, ChatCb(action="list", page=page))],
    ]
    return Screen("business", text, buttons)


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
        screen = await chats_screen(services, user, lang, prefs)
    else:
        screen = await business_screen(services, user, lang, prefs)
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    await answer(callback, notice, show_alert=bool(notice))


async def _catch(callback: CallbackQuery, services: Services, user: User, lang: str, on: bool, chat: Chat | None = None) -> None:
    """The answer to "where to catch deleted messages?": everywhere, nowhere or in this chat."""
    if not await services.catch_deleted(user, on, chat.chat_id if chat is not None else None):
        await answer(callback, t(lang, "pro.required", price=services.config.pro_price_stars), show_alert=True)
        return
    prefs = await services.settings.prefs(user.id)
    await replace_text(callback, catch_done(lang, prefs, on, chat_title(chat) if chat is not None else None))
    await answer(callback)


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

    if action in {"catch_all", "catch_off"}:  # the question of `.antidelete`
        await _catch(callback, services, user, lang, action == "catch_all")
        return
    chat = await business.get_chat(user.id, chat_id)
    if chat is None:  # ownership check: only the user's own chats
        await answer(callback, t(lang, "err.not_found"), show_alert=True)
        return
    if action == "catch_here":
        await _catch(callback, services, user, lang, True, chat)
        return
    if action == "allow_now":  # button under "chat not allowed" notice
        await business.set_chat_allowed(user.id, chat_id, True)
        await services.audit.log(user.id, "chat.allowed", chat_id=chat_id, allowed=True)
        await replace_text(callback, t(lang, "dispatch.chat_allowed_now", chat=h(chat_title(chat))))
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
        title = h(chat_title(chat))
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
            before = await answering_modes(services.modes, user.id, chat_id)
            await service.enable(user.id, chat_id)
            after = await answering_modes(services.modes, user.id, chat_id)
            if text := tip(services.registry, lang, chat_title(chat), before, after):
                await notify_user(services.bot, user.telegram_id, text)
            notice = t(lang, f"{action}.enabled", chat=title)
    elif action == "modes_off":
        notice = t(lang, "features.modes_off_done", count=await services.switch.modes_off(user.id, chat_id))
    elif action == "clear":
        yes, no = (ChatCb(action=to, chat_id=chat_id, page=page).pack() for to in ("clear_yes", "open"))
        confirm = confirm_row(t(lang, "btn.delete"), yes, t(lang, "btn.cancel"), no)
        screen = Screen("business", t(lang, "chats.clear_confirm", chat=one_line(chat_title(chat))), [confirm])
        await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
        await answer(callback)
        return
    elif action == "clear_yes":
        deleted = await services.privacy.clear_archive(user.id, chat_id)
        notice = t(lang, "chats.cleared", messages=count(lang, "message", deleted))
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
