"""Telegram Business updates: connection changes, messages, edits and deletions.

Updates arrive with a `business_connection_id`; the owner is the account that connected
GHOSTBOX. Messages from the owner are "outgoing", messages from the other person
"incoming". Messages a bot sent on the owner's behalf carry `sender_business_bot` and are
never answered (loop protection).
"""

from __future__ import annotations

import asyncio
import logging
import random
import time

from aiogram import Bot, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BusinessConnection, BusinessMessagesDeleted, InlineKeyboardMarkup, Message

from app.commands.implementations.groups import MUTE
from app.commands.implementations.humor import BULL, BULL_AUTO_GAP
from app.commands.parser import parse_command
from app.commands.registry import ChatKind
from app.container import Services
from app.database.models import User
from app.handlers.stop_word import is_stop_word, stop_spam
from app.i18n import t
from app.integrations.telegram import ChatSender, notify_user
from app.keyboards.callbacks import ChatCb, NavCb
from app.keyboards.common import PRIMARY, SUCCESS, btn
from app.services.banwords import find_banned
from app.services.business_service import ConnectionInfo, chat_title
from app.services.chat_modes import ANTIMAT, BAN, ECHO, GHOST, MEME, ROAST, SOKRAT
from app.services.context_cache import CachedMessage
from app.services.notify import TaskTarget
from app.services.profanity import has_profanity
from app.services.settings_service import Prefs
from app.services.stalk_service import watch_incoming
from app.utils.formatting import display_name, h
from app.utils.media import message_text

logger = logging.getLogger(__name__)
router = Router(name="business")

_cmd_delete_warned: set[int] = set()


async def owner_context(services: Services, info: ConnectionInfo) -> tuple[User, Prefs, str] | None:
    user = await services.users.get(info.user_id)
    if user is None or user.is_blocked:
        return None
    config = services.config
    if config.allowed_user_ids and user.telegram_id not in config.allowed_user_ids and user.telegram_id not in config.admin_ids:
        return None  # private mode: connections of other accounts are ignored
    prefs = await services.settings.prefs(user.id)
    return user, prefs, services.settings.resolve_language(prefs, user.language_code)


def rights_lines(lang: str, info: ConnectionInfo) -> str:
    from app.services.business_service import USED_RIGHTS

    lines = [t(lang, "biz.rights")]
    lines += [f"{'✅' if info.can(k) else '❌'} {t(lang, f'right.{k}')}" for k in USED_RIGHTS]
    return "\n".join(lines)


# ---------------------------------------------------------------------- connection
@router.business_connection()
async def on_connection(connection: BusinessConnection, services: Services) -> None:
    change = await services.business.apply_update(connection)
    info = change.info
    context = await owner_context(services, info)
    if context is None:
        return
    user, _, lang = context
    menu = InlineKeyboardMarkup(inline_keyboard=[[btn(t(lang, "biz.btn_chats"), NavCb(to="chats").pack(), PRIMARY)]])
    if not info.is_enabled:
        # The owner disconnected GHOSTBOX: stop everything that acts in their chats.
        # Chat modes (echo, Socrates) stay saved: no updates arrive while disconnected.
        cancelled = await services.tasks.cancel_where(user.id, status="disconnected")
        services.sokrat.reset_context(user.id)
        await services.audit.log(user.id, "business.disconnected", tasks=len(cancelled))
        if change.created or change.enabled_changed:
            await notify_user(services.bot, user.telegram_id, t(lang, "biz.event_disconnected"))
        return
    if change.created or change.enabled_changed:
        await services.audit.log(user.id, "business.connected", rights=[k for k, v in info.rights.items() if v])
        await notify_user(
            services.bot, user.telegram_id, t(lang, "biz.event_connected", rights=rights_lines(lang, info)), reply_markup=menu
        )
        return
    if change.added_rights or change.removed_rights:
        changes = [t(lang, "biz.right_added", right=t(lang, f"right.{k}")) for k in change.added_rights]
        changes += [t(lang, "biz.right_removed", right=t(lang, f"right.{k}")) for k in change.removed_rights]
        await services.audit.log(user.id, "business.rights_changed", added=change.added_rights, removed=change.removed_rights)
        await notify_user(services.bot, user.telegram_id, t(lang, "biz.event_rights_changed", changes="\n".join(changes)))


# ---------------------------------------------------------------------- messages
def _is_outgoing(message: Message, info: ConnectionInfo) -> bool:
    # Only the account owner's own messages are outgoing. A message sent by a bot on behalf of
    # the OTHER person (their own Business connection) has sender_business_bot set too, so that
    # field alone must never make a message "ours": the other side could then run commands here.
    return message.from_user is not None and message.from_user.id == info.owner_telegram_id


def _cached(message: Message, outgoing: bool) -> CachedMessage:
    sender = message.from_user
    name = display_name(sender.first_name, sender.last_name, sender.username) if sender else "?"
    return CachedMessage(
        message_id=message.message_id,
        sender_id=sender.id if sender else None,
        sender_name=name,
        is_owner=outgoing,
        text=message_text(message) or "",
        ts=time.time(),
    )


async def _handle_command(
    services: Services, bot: Bot, message: Message, info: ConnectionInfo, user: User, prefs: Prefs, lang: str, allowed: bool
) -> bool:
    """Run a dot-command typed by the owner. Returns True if the message was a known command."""
    parsed = parse_command(message.text)
    if parsed is None or services.registry.get(parsed.name) is None:
        return False  # ".net" or "...": ordinary text, leave it alone
    title = chat_title(message.chat)
    if not allowed:
        markup = InlineKeyboardMarkup(
            inline_keyboard=[[btn(t(lang, "dispatch.btn_allow_chat"), ChatCb(action="allow_now", chat_id=message.chat.id).pack(), SUCCESS)]]
        )
        await notify_user(
            bot, user.telegram_id, t(lang, "dispatch.chat_not_allowed", chat=h(title), name=h(parsed.name)), reply_markup=markup
        )
        return True
    if prefs.get("business.delete_commands"):
        sender = ChatSender(bot, message.chat.id, business_connection_id=info.connection_id)
        deleted = info.can("can_delete_all_messages") and await sender.delete([message.message_id])
        if not deleted and user.id not in _cmd_delete_warned:
            _cmd_delete_warned.add(user.id)
            await notify_user(bot, user.telegram_id, t(lang, "biz.cmd_not_deleted"))
    await services.dispatcher.dispatch(bot=bot, message=message, kind=ChatKind.BUSINESS, user=user, lang=lang, prefs=prefs, connection=info)
    return True


_bull_last: dict[tuple[int, int], float] = {}
_bull_tasks: set[asyncio.Task[None]] = set()


async def _bull_reply(services: Services, bot: Bot, info: ConnectionInfo, user_id: int, chat_id: int, prefs: Prefs) -> None:
    key = (user_id, chat_id)
    now = time.monotonic()
    if now - _bull_last.get(key, 0.0) < BULL_AUTO_GAP:
        return  # the other person sends a burst: answer it once
    _bull_last[key] = now
    sender = ChatSender(bot, chat_id, business_connection_id=info.connection_id, max_flood_wait=30)
    phrases = services.bull.pick(user_id, chat_id, prefs, random.randint(1, 3))
    try:
        for index, phrase in enumerate(phrases):
            if index:
                await asyncio.sleep(random.uniform(0.3, 0.5))
            await sender.send_text(phrase)
    except Exception:
        logger.exception("bull auto-reply failed")


async def _muted(services: Services, user_id: int, chat_id: int) -> bool:
    return await _timed_mode(services, user_id, chat_id, MUTE)


async def _timed_mode(services: Services, user_id: int, chat_id: int, feature: str) -> bool:
    enabled, config = await services.modes.get(user_id, chat_id, feature)
    if not enabled:
        return False
    until = config.get("until")
    if until is not None and until <= time.time():
        await services.modes.set(user_id, chat_id, feature, False, {})
        return False
    return True


DUEL = "duel"  # reason: the sender lost a duel less than a minute ago
OWNER_CHECK_TTL = 60.0  # seconds a passed owner/subscription check is trusted by the fast delete path


async def _owner_may_use(services: Services, info: ConnectionInfo) -> bool:
    """Owner not blocked and with access (trial, Pro, channel); a passed check is cached in memory."""
    cache = services.business.owner_ok_until
    now = time.monotonic()
    if cache.get(info.user_id, 0.0) > now:
        return True
    context = await owner_context(services, info)
    if context is None:
        return False
    user = context[0]
    if not await services.pro.has_access(user.id, user.telegram_id):
        return False
    if len(cache) > 50_000:
        cache.clear()
    cache[info.user_id] = now + OWNER_CHECK_TTL
    return True


async def _delete_reason(services: Services, user_id: int, message: Message, outgoing: bool) -> str | None:
    """Why this message must go: a mute, a lost duel, swearing or a forbidden word."""
    chat_id = message.chat.id
    text = message.text or message.caption
    if outgoing and (message.sender_business_bot is not None or (text or "").lstrip().startswith(".")):
        return None  # what the bot sent for the owner, and the owner's commands
    if not outgoing and await _muted(services, user_id, chat_id):
        return MUTE
    if services.duel.is_silenced(user_id, chat_id, owner=outgoing):
        return DUEL
    enabled, config = await services.modes.get(user_id, chat_id, ANTIMAT)
    if enabled and (not outgoing or config.get("own")) and has_profanity(text):
        return ANTIMAT
    if not outgoing:
        enabled, config = await services.modes.get(user_id, chat_id, BAN)
        if enabled and find_banned(text, config.get("words", [])):
            return BAN
    return None


async def _fast_delete(services: Services, bot: Bot, info: ConnectionInfo, message: Message, outgoing: bool) -> bool:
    """Mute and word filters run before anything else: no database writes, the message goes at once.

    True = the message was handled here (deleted, or muted without the right to delete).
    """
    user_id, chat_id = info.user_id, message.chat.id
    reason = await _delete_reason(services, user_id, message, outgoing)
    if reason is None or not await _owner_may_use(services, info):
        return False
    if not info.can("can_delete_all_messages"):
        return reason == MUTE
    try:
        await bot.delete_business_messages(info.connection_id, [message.message_id])
    except TelegramAPIError as exc:
        logger.warning("%s delete failed: %s", reason, exc)
        return reason == MUTE
    if reason in {ANTIMAT, BAN}:
        _, config = await services.modes.get(user_id, chat_id, reason)
        await services.modes.update_config(user_id, chat_id, reason, count=int(config.get("count", 0)) + 1)
    return True


@router.business_message()
async def on_business_message(message: Message, bot: Bot, services: Services) -> None:
    if not message.business_connection_id:
        return
    info = await services.business.get(message.business_connection_id)
    if info is None or not info.is_enabled:
        return
    outgoing = _is_outgoing(message, info)
    if await _fast_delete(services, bot, info, message, outgoing):
        return
    context = await owner_context(services, info)
    if context is None:
        return
    user, prefs, lang = context
    paid = await services.pro.has_access(user.id, user.telegram_id)
    chat = await services.business.touch_chat(info, message.chat)

    if outgoing and message.sender_business_bot is None and message.text:
        if await _handle_command(services, bot, message, info, user, prefs, lang, chat.is_allowed):
            return
    if not chat.is_allowed or not paid:
        return  # chats the owner did not allow, or the trial is over without Pro
    if outgoing and message.sender_business_bot is None:
        await services.ghost.schedule_vanish(user.id, info, message)
    if not outgoing and is_stop_word(message.text):
        # The other person says "стоп": stop sending to them right away.
        await stop_spam(services, bot, user.id, user.telegram_id, message.chat.id, chat.title, lang)
    if not outgoing:
        await watch_incoming(services.modes, bot, user.id, user.telegram_id, message, lang)
        if await services.modes.is_enabled(user.id, message.chat.id, GHOST):
            try:
                await services.ghost.copy_to_owner(user.telegram_id, chat.title, message, lang)
            except TelegramAPIError as exc:
                logger.warning("ghost copy failed: %s", exc)

    if prefs.get("storage.enabled") or prefs.get("antidelete.enabled"):
        await services.store.store(
            user_id=user.id,
            connection_id=info.connection_id,
            message=message,
            is_outgoing=outgoing,
            with_media=bool(prefs.get("storage.media")),
        )
    cached = _cached(message, outgoing)
    services.context_cache.add(user.id, message.chat.id, cached)

    if outgoing:
        return  # echo and Socrates only react to the other person
    if not info.can("can_reply"):
        return
    duel_sender = ChatSender(bot, message.chat.id, business_connection_id=info.connection_id, max_flood_wait=30)
    if services.duel.accept(user.id, message, duel_sender, chat.title, lang):
        return  # the dice belongs to the game: echo and other modes must not answer it
    if await _timed_mode(services, user.id, message.chat.id, BULL):
        task = asyncio.create_task(_bull_reply(services, bot, info, user.id, message.chat.id, prefs))
        _bull_tasks.add(task)
        task.add_done_callback(_bull_tasks.discard)
    if await services.modes.is_enabled(user.id, message.chat.id, ECHO):
        sender = ChatSender(bot, message.chat.id, business_connection_id=info.connection_id, max_flood_wait=30)
        await services.echo.handle_incoming(user.id, sender, message)
    sokrat_on = await services.modes.is_enabled(user.id, message.chat.id, SOKRAT)
    roast_on = await services.modes.is_enabled(user.id, message.chat.id, ROAST)
    meme_on = await services.modes.is_enabled(user.id, message.chat.id, MEME)
    if cached.text and (sokrat_on or roast_on or meme_on):
        target = TaskTarget(
            user_id=user.id,
            owner_telegram_id=user.telegram_id,
            chat_id=message.chat.id,
            chat_title=chat.title,
            kind=ChatKind.BUSINESS.value,
            business_connection_id=info.connection_id,
            lang=lang,
        )
        if sokrat_on:
            services.sokrat.on_incoming(target, cached)
        if roast_on:
            services.roast_mode.on_incoming(target, cached)
        if meme_on:
            services.meme_mode.on_incoming(target, cached)


@router.edited_business_message()
async def on_business_edit(message: Message, bot: Bot, services: Services) -> None:
    if not message.business_connection_id:
        return
    info = await services.business.get(message.business_connection_id)
    if info is None or not info.is_enabled:
        return
    context = await owner_context(services, info)
    if context is None:
        return
    user, prefs, lang = context
    if not await services.pro.has_access(user.id, user.telegram_id):
        return
    if not await services.business.is_chat_allowed(user.id, message.chat.id):
        return
    outgoing = _is_outgoing(message, info)
    text = message_text(message)
    if text:
        services.context_cache.update_text(user.id, message.chat.id, message.message_id, text)

    if prefs.get("storage.enabled") or prefs.get("antidelete.enabled"):
        result = await services.store.record_edit(user.id, message)
        notify = prefs.get("antidelete.enabled") and prefs.get("antidelete.edits") and (not outgoing or prefs.get("antidelete.own"))
        if result is not None and notify:
            await services.antidelete.notify_edited(
                owner_telegram_id=user.telegram_id, lang=lang, chat_title=chat_title(message.chat), result=result
            )
    if not outgoing and info.can("can_reply") and await services.modes.is_enabled(user.id, message.chat.id, ECHO):
        await services.echo.handle_edit(ChatSender(bot, message.chat.id, business_connection_id=info.connection_id), message)


@router.deleted_business_messages()
async def on_business_deleted(event: BusinessMessagesDeleted, services: Services) -> None:
    info = await services.business.get(event.business_connection_id)
    if info is None:
        return
    context = await owner_context(services, info)
    if context is None:
        return
    user, prefs, lang = context
    if not await services.pro.has_access(user.id, user.telegram_id):
        return
    if not (prefs.get("storage.enabled") or prefs.get("antidelete.enabled")):
        return
    rows = await services.store.mark_deleted(user.id, event.chat.id, list(event.message_ids))
    if rows and prefs.get("antidelete.enabled"):
        await services.antidelete.deleted(
            user_id=user.id,
            owner_telegram_id=user.telegram_id,
            chat_id=event.chat.id,
            lang=lang,
            tz=str(prefs.get("timezone")),
            prefs=prefs,
            chat_title=chat_title(event.chat),
            rows=rows,
        )
