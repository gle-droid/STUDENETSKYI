"""Chat archive (.antichat): choose a chat, period and media, then receive one HTML file."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardMarkup, Message

from app.container import Services
from app.database.models import User
from app.database.repositories import ChatRepo, MessageRepo
from app.handlers.common import answer, menu_message
from app.handlers.states import ArchiveInput
from app.i18n import t
from app.keyboards.callbacks import ArcCb
from app.keyboards.common import DANGER, SUCCESS, back_button, btn
from app.services.archive_service import ArchiveError, ArchiveRequest, parse_custom_period, period_bounds
from app.ui.screen import Screen
from app.utils.formatting import fmt_datetime, h, to_local, truncate

logger = logging.getLogger(__name__)
router = Router(name="antichat")

PERIODS = ("all", "1", "7", "30")
MAX_CHATS = 30


def resolve_period(period: str) -> tuple[datetime | None, datetime | None]:
    """`all`, `1`, `7`, `30` or a custom range encoded as `c<since>_<until>` (unix seconds)."""
    if period.startswith("c"):
        since_raw, until_raw = period[1:].split("_", 1)
        return datetime.fromtimestamp(int(since_raw), UTC), datetime.fromtimestamp(int(until_raw), UTC)
    return period_bounds(period)


def encode_custom(since: datetime, until: datetime) -> str:
    return f"c{int(since.timestamp())}_{int(until.timestamp())}"


def period_label(lang: str, period: str, tz: str) -> str:
    if period.startswith("c"):
        since, until = resolve_period(period)
        assert since is not None and until is not None
        return f"📅 {to_local(since, tz):%d.%m.%Y}–{to_local(until, tz):%d.%m.%Y}"
    return t(lang, f"antichat.period_{period}")


async def show_chat_choice(services: Services, user: User, lang: str, dm_chat_id: int, edit: Message | None) -> None:
    prefs = await services.settings.prefs(user.id)
    async with services.db.session() as s:
        stats = sorted(await MessageRepo(s).chats_with_messages(user.id), key=lambda item: -item[1])[:MAX_CHATS]
        titles = {}
        for chat_id, _ in stats:
            chat = await ChatRepo(s).get(user.id, chat_id)
            titles[chat_id] = (chat.chat_title if chat else None) or str(chat_id)
    storage_on = bool(prefs.get("storage.enabled"))
    if not stats:
        text = t(lang, "antichat.no_chats" if storage_on else "antichat.need_storage")
    else:
        text = t(lang, "antichat.choose_chat")
        if not storage_on:
            text += "\n\n" + t(lang, "antichat.no_storage_note")
    buttons = [
        [btn(f"{h(truncate(titles[chat_id], 40))} · {count}", ArcCb(action="opt", chat_id=chat_id).pack())] for chat_id, count in stats
    ]
    buttons.append([back_button(lang, "main")])
    await services.ui.show(dm_chat_id, lang, Screen("archive", text, InlineKeyboardMarkup(inline_keyboard=buttons)), edit=edit)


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
        first, last, count = await MessageRepo(s).chat_bounds(user.id, chat_id)
        chat = await ChatRepo(s).get(user.id, chat_id)
    title = (chat.chat_title if chat else None) or str(chat_id)
    if count == 0 or first is None or last is None:
        text = t(lang, "antichat.no_chats" if prefs.get("storage.enabled") else "antichat.need_storage")
        markup = InlineKeyboardMarkup(inline_keyboard=[[btn(t(lang, "btn.back"), ArcCb(action="list").pack(), DANGER)]])
        return await services.ui.show(owner_chat_id, lang, Screen("archive", text, markup), edit=edit)

    text = t(lang, "antichat.options", chat=h(title), count=count, first=fmt_datetime(first, tz), last=fmt_datetime(last, tz))
    if period.startswith("c"):
        text += "\n" + period_label(lang, period, tz)
    if not prefs.get("storage.enabled"):
        text += "\n\n" + t(lang, "antichat.no_storage_note")
    if notice:
        text += "\n\n" + notice

    m = int(media)
    period_row = [
        btn(
            ("✅ " if period == p else "") + t(lang, f"antichat.period_{p}"), ArcCb(action="opt", chat_id=chat_id, period=p, media=m).pack()
        )
        for p in PERIODS
    ]
    buttons = [
        period_row[:2],
        period_row[2:],
        [
            btn(
                ("✅ " if period.startswith("c") else "") + t(lang, "antichat.period_custom"),
                ArcCb(action="custom", chat_id=chat_id, media=m).pack(),
            )
        ],
        [
            btn(
                t(lang, "antichat.media_on" if media else "antichat.media_off"),
                ArcCb(action="opt", chat_id=chat_id, period=period, media=1 - m).pack(),
            )
        ],
        [btn(t(lang, "antichat.btn_build"), ArcCb(action="build", chat_id=chat_id, period=period, media=m).pack(), SUCCESS)],
        [btn(t(lang, "btn.back"), ArcCb(action="list").pack(), DANGER)],
    ]
    return await services.ui.show(owner_chat_id, lang, Screen("archive", text, InlineKeyboardMarkup(inline_keyboard=buttons)), edit=edit)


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
    try:
        result = await services.archive.build(request)
    except ArchiveError as exc:
        return t(lang, exc.key)
    try:
        caption = t(lang, "antichat.done", chat=h(result.chat_title), messages=result.messages, media=result.media)
        if result.skipped:
            caption += "\n" + t(lang, "antichat.skipped", count=len(result.skipped))
        await services.bot.send_document(owner_chat_id, FSInputFile(result.path, filename=result.path.name), caption=caption)
        await services.audit.log(user.id, "antichat.sent", chat_id=chat_id, messages=result.messages, media=result.media, size=result.size)
        return None
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        logger.warning("archive send failed: %s", exc)
        await services.audit.log(user.id, "antichat.sent", "error", chat_id=chat_id, error=type(exc).__name__)
        return t(lang, "err.generic")
    finally:
        await services.archive.cleanup(result)


@router.callback_query(ArcCb.filter())
async def on_archive(callback: CallbackQuery, callback_data: ArcCb, services: Services, user: User, lang: str, state: FSMContext) -> None:
    if await state.get_state() == ArchiveInput.custom_period.state:
        await state.clear()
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
        markup = InlineKeyboardMarkup(
            inline_keyboard=[[btn(t(lang, "btn.cancel"), ArcCb(action="opt", chat_id=data.chat_id, media=data.media).pack(), DANGER)]]
        )
        message = await services.ui.show(owner_chat, lang, Screen("archive", t(lang, "antichat.custom_prompt"), markup), edit=edit)
        await state.update_data(chat_id=data.chat_id, media=data.media, menu_id=message.message_id if message else None)
    elif data.action == "build":
        if services.archive.is_busy(user.id):
            await answer(callback, t(lang, "antichat.busy"), show_alert=True)
            return
        await answer(callback, t(lang, "antichat.building"))
        progress = await services.ui.show(owner_chat, lang, Screen("archive", t(lang, "antichat.building")), edit=edit)
        notice = await build_and_send(services, user, lang, owner_chat, data.chat_id, data.period, bool(data.media))
        await show_options(services, user, lang, owner_chat, data.chat_id, data.period, bool(data.media), progress, notice)
        return
    await answer(callback)


@router.message(ArchiveInput.custom_period, F.text)
async def on_custom_period(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    if raw.startswith("/"):
        return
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
