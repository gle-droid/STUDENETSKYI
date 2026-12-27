"""Chat archive (.antichat): choose a chat, period and media, then receive one HTML file."""

from __future__ import annotations

import logging
from contextlib import aclosing
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message

from app.container import Services
from app.database.models import User
from app.database.repositories import ChatRepo, MessageRepo
from app.handlers.common import answer, menu_message, start_refusal
from app.handlers.states import ArchiveInput
from app.i18n import number, t
from app.integrations.telegram import FloodWaitTooLong, send_file
from app.keyboards.callbacks import ArcCb, NavCb
from app.keyboards.common import PRIMARY, back_button, btn, rows, toggle
from app.services.archive_service import ArchiveError, ArchiveRequest, parse_custom_period, part_caption, period_bounds
from app.services.settings_service import Prefs
from app.ui.screen import Screen
from app.utils.formatting import fmt_datetime, one_line, to_local, truncate

logger = logging.getLogger(__name__)
router = Router(name="antichat")

PERIODS = ("all", "1", "7", "30")
MAX_CHATS = 30


def resolve_period(period: str) -> tuple[datetime | None, datetime | None]:
    """`all`, `1`, `7`, `30` or a custom range encoded as `c<since>_<until>` (unix seconds)."""
    if period.startswith("c"):
        since_raw, until_raw = period[1:].split("_", 1)
        try:
            return datetime.fromtimestamp(int(since_raw), UTC), datetime.fromtimestamp(int(until_raw), UTC)
        except (OverflowError, OSError) as exc:  # a date no calendar has
            raise ValueError(period) from exc
    return period_bounds(period)


def encode_custom(since: datetime, until: datetime) -> str:
    return f"c{int(since.timestamp())}_{int(until.timestamp())}"


def period_label(lang: str, period: str, tz: str) -> str:
    if period.startswith("c"):
        since, until = resolve_period(period)
        assert since is not None and until is not None
        return f"{to_local(since, tz):%d.%m.%Y}–{to_local(until, tz):%d.%m.%Y}"
    return t(lang, f"antichat.period_{period}")


async def show_chat_choice(services: Services, user: User, lang: str, dm_chat_id: int, edit: Message | None) -> None:
    prefs = await services.settings.prefs(user.id)
    async with services.db.session() as s:
        stats = sorted(await MessageRepo(s).chats_with_messages(user.id), key=lambda item: -item[1])[:MAX_CHATS]
        titles = await ChatRepo(s).titles(user.id, [chat_id for chat_id, _ in stats])
    buttons = [
        [btn(f"{truncate(titles.get(chat_id, str(chat_id)), 35)} · {number(lang, stored)}", ArcCb(action="opt", chat_id=chat_id).pack())]
        for chat_id, stored in stats
    ]
    buttons += _storage_button(lang, prefs)
    screen = Screen("archive", _chat_choice_text(lang, prefs, bool(stats)), [*buttons, [back_button(lang, "main")]])
    await services.ui.show(dm_chat_id, lang, screen, edit=edit)


def _chat_choice_text(lang: str, prefs: Prefs, any_chats: bool) -> str:
    storage_on = bool(prefs.get("storage.enabled"))
    if not any_chats:
        return t(lang, "antichat.no_chats" if storage_on else "antichat.need_storage")
    return t(lang, "antichat.choose_chat") + ("" if storage_on else "\n\n" + t(lang, "antichat.no_storage_note"))


def _storage_button(lang: str, prefs: Prefs) -> list[list[InlineKeyboardButton]]:
    """The way to the switch, while nothing new gets into the archive."""
    if prefs.get("storage.enabled"):
        return []
    return [[btn(t(lang, "settings.btn_privacy"), NavCb(to="privacy").pack(), PRIMARY)]]


async def show_options(
    services: Services,
    user: User,
    lang: str,
    owner_chat_id: int,
    chat_id: int,
    period: str,
    media: bool,
    edit: Message | None,
    notice: str | None = None,
) -> Message | None:
    prefs = await services.settings.prefs(user.id)
    tz = str(prefs.get("timezone"))
    async with services.db.session() as s:
        first, last, stored = await MessageRepo(s).chat_bounds(user.id, chat_id)
        chat = await ChatRepo(s).get(user.id, chat_id)
    back = [back_button(lang, ArcCb(action="list"))]
    if stored == 0 or first is None or last is None:
        screen = Screen("archive", _chat_choice_text(lang, prefs, False), [*_storage_button(lang, prefs), back])
        return await services.ui.show(owner_chat_id, lang, screen, edit=edit)

    title = (chat.chat_title if chat else None) or str(chat_id)
    parts = [
        t(
            lang,
            "antichat.options",
            chat=one_line(title),
            count=number(lang, stored),
            first=fmt_datetime(first, tz),
            last=fmt_datetime(last, tz),
        )
    ]
    if not prefs.get("storage.enabled"):
        parts.append(t(lang, "antichat.no_storage_note"))
    if notice:
        parts.append(notice)

    def options(period: str, media: bool, action: str = "opt") -> str:
        return ArcCb(action=action, chat_id=chat_id, period=period, media=int(media)).pack()

    custom = period.startswith("c")
    periods = [btn(("✅ " if period == p else "") + t(lang, f"antichat.period_{p}"), options(p, media)) for p in PERIODS]
    custom_label = f"✅ {period_label(lang, period, tz)}" if custom else t(lang, "antichat.period_custom")
    buttons = [
        t(lang, "antichat.group_period"),
        *rows(periods, 2),
        [btn(custom_label, options("all", media, "custom"))],
        [toggle(t(lang, "antichat.media"), media, options(period, not media))],
        [btn(t(lang, "antichat.btn_build"), options(period, media, "build"), PRIMARY)],
        back,
    ]
    return await services.ui.show(owner_chat_id, lang, Screen("archive", "\n\n".join(parts), buttons), edit=edit)


async def build_and_send(
    services: Services, user: User, lang: str, owner_chat_id: int, chat_id: int, period: str, media: bool
) -> str | None:
    """Build the archive and send it. Returns a notice to show, or None on success."""
    prefs = await services.settings.prefs(user.id)
    since, until = resolve_period(period)
    request = ArchiveRequest(
        user_id=user.id,
        owner_telegram_id=user.telegram_id,
        chat_id=chat_id,
        since=since,
        until=until,
        include_media=media,
        lang=lang,
        tz=str(prefs.get("timezone")),
    )
    messages = media_files = size = 0
    try:
        async with aclosing(services.archive.parts(request)) as parts:
            async for part in parts:
                await send_file(services.bot, owner_chat_id, part.path, part.filename, part_caption(lang, part))
                messages, media_files, size = messages + part.messages, media_files + part.media, size + part.size
    except ArchiveError as exc:
        return t(lang, exc.key)
    except (TelegramAPIError, FloodWaitTooLong) as exc:
        logger.warning("archive send failed: %s", exc)
        await services.audit.log(user.id, "antichat.sent", "error", chat_id=chat_id, error=type(exc).__name__)
        return t(lang, "antichat.send_failed")
    await services.audit.log(user.id, "antichat.sent", chat_id=chat_id, messages=messages, media=media_files, size=size)
    return None


@router.callback_query(ArcCb.filter())
async def on_archive(callback: CallbackQuery, callback_data: ArcCb, services: Services, user: User, lang: str, state: FSMContext) -> None:
    if await state.get_state() == ArchiveInput.custom_period.state:
        await state.clear()
    problem = await start_refusal(services, user, lang, "antichat")
    if problem is not None:
        await answer(callback, problem, show_alert=True)
        return
    edit = menu_message(callback)
    owner_chat = callback.from_user.id
    data = callback_data
    try:
        resolve_period(data.period)
    except (ValueError, KeyError):
        await answer(callback, t(lang, "err.callback_expired"), show_alert=True)
        return

    if data.action == "list":
        await show_chat_choice(services, user, lang, owner_chat, edit)
    elif data.action == "opt":
        await show_options(services, user, lang, owner_chat, data.chat_id, data.period, bool(data.media), edit)
    elif data.action == "custom":
        await state.set_state(ArchiveInput.custom_period)
        cancel = btn(t(lang, "btn.cancel"), ArcCb(action="opt", chat_id=data.chat_id, media=data.media).pack())
        message = await services.ui.show(owner_chat, lang, Screen("archive", t(lang, "antichat.custom_prompt"), [[cancel]]), edit=edit)
        await state.update_data(chat_id=data.chat_id, media=data.media, menu_id=message.message_id if message else None)
    elif data.action == "build":
        if services.archive.is_busy(user.id):
            await answer(callback, t(lang, "antichat.busy"), show_alert=True)
            return
        await answer(callback, t(lang, "antichat.building"))
        progress = await services.ui.show(owner_chat, lang, Screen("archive", t(lang, "antichat.building_screen")), edit=edit)
        notice = await build_and_send(services, user, lang, owner_chat, data.chat_id, data.period, bool(data.media))
        await show_options(services, user, lang, owner_chat, data.chat_id, data.period, bool(data.media), progress, notice)
        return
    await answer(callback)


@router.message(ArchiveInput.custom_period, F.text)
async def on_custom_period(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    problem = await start_refusal(services, user, lang, "antichat")
    if problem is not None:
        await state.clear()
        await message.answer(problem)
        return
    raw = (message.text or "").strip()
    prefs = await services.settings.prefs(user.id)
    try:
        since, until = parse_custom_period(raw, str(prefs.get("timezone")))
    except ValueError:
        await message.answer(t(lang, "antichat.custom_invalid"))
        return
    data = await state.get_data()
    await state.clear()
    if data.get("menu_id"):
        try:
            await services.bot.delete_message(message.chat.id, data["menu_id"])
        except TelegramBadRequest:
            pass
    await show_options(
        services, user, lang, message.chat.id, int(data.get("chat_id", 0)), encode_custom(since, until), bool(data.get("media", 1)), None
    )
