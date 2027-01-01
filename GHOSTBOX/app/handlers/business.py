"""Telegram Business updates: connection changes, messages, edits and deletions.

Updates arrive with a `business_connection_id`; the owner is the account that connected
GHOSTBOX. Messages from the owner are "outgoing", messages from the other person
"incoming". Messages a bot sent on the owner's behalf carry `sender_business_bot` and are
never answered (loop protection; for a partner who uses GHOSTBOX too see `auto_answers`).
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Any

from aiogram import Bot, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BusinessConnection, BusinessMessagesDeleted, InlineKeyboardMarkup, Message
from sqlalchemy.exc import SQLAlchemyError

from app.commands.implementations.groups import MUTE
from app.commands.implementations.humor import BULL, BULL_AUTO_GAP
from app.commands.parser import parse_command
from app.commands.registry import ChatKind, CommandSpec
from app.container import Services
from app.database.models import User
from app.handlers.recordings import remake
from app.handlers.stop_word import stop_spam_on_request
from app.handlers.subscribe import subscribe_buttons
from app.i18n import count, t
from app.integrations.telegram import SEND_ERRORS, ChatSender, FloodWaitTooLong, call_with_retry, notify_user
from app.keyboards.callbacks import ChatCb, NavCb
from app.keyboards.common import PRIMARY, SUCCESS, btn, catch_button
from app.services.auto_answers import is_from_bot
from app.services.banwords import find_banned
from app.services.business_service import ConnectionInfo, chat_title
from app.services.chat_modes import (
    ANTIGIF,
    ANTIMAT,
    BAN,
    ECHO,
    GHOST,
    MEME,
    NODELETE,
    PIKMI,
    RHYME,
    ROAST,
    ROLE,
    SOKRAT,
    TWIN,
    VANISH,
    WARN,
)
from app.services.context_cache import CachedMessage
from app.services.notify import TaskTarget
from app.services.one_mode_tip import answering_modes, tip
from app.services.pikmi_service import FLOOD_WAIT
from app.services.profanity import has_profanity
from app.services.settings_service import Prefs
from app.services.stalk_service import watch_incoming
from app.services.update_order import Turn
from app.services.warn_service import FLOOD_WAIT as WARN_FLOOD_WAIT
from app.utils.formatting import display_name, h
from app.utils.media import is_sticker_or_gif, message_text
from app.utils.recent import RecentDict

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
        text = t(lang, "biz.event_connected", rights=rights_lines(lang, info))
        if not await services.channel.allows(user.telegram_id, ask_again=True):
            days = count(lang, "day", services.config.pro_trial_days)
            text += "\n\n" + (t(lang, "sub.left_trial", days=days) if await services.pro.trial_waits(user.id) else t(lang, "sub.left"))
            menu = InlineKeyboardMarkup(inline_keyboard=subscribe_buttons(services, lang))
        elif await services.pro.start_trial(user.id):
            await services.audit.log(user.id, "pro.trial")
            text += "\n\n" + t(lang, "pro.trial_started", days=count(lang, "day", services.config.pro_trial_days))
        if await services.antidelete_offered(user):
            text += "\n\n" + t(lang, "antidelete.offer")
            menu.inline_keyboard.insert(0, [catch_button(lang)])
        await notify_user(services.bot, user.telegram_id, text, reply_markup=menu)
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
        by_bot=message.sender_business_bot is not None,
    )


def _command(services: Services, message: Message) -> CommandSpec | None:
    """The command in this message. None: ".net" or "...", ordinary text."""
    parsed = parse_command(message.text)
    return services.registry.get(parsed.name) if parsed is not None else None


async def _run_command(
    services: Services,
    bot: Bot,
    message: Message,
    spec: CommandSpec,
    info: ConnectionInfo,
    user: User,
    prefs: Prefs,
    lang: str,
    allowed: bool,
) -> None:
    """Run a dot-command typed by the owner."""
    title = chat_title(message.chat)
    if not allowed and not spec.turns_off:
        services.audit.note(user.id, f"command.{spec.name}", "refused", why="dispatch.chat_not_allowed", chat_id=message.chat.id)
        markup = InlineKeyboardMarkup(
            inline_keyboard=[[btn(t(lang, "dispatch.btn_allow_chat"), ChatCb(action="allow_now", chat_id=message.chat.id).pack(), SUCCESS)]]
        )
        await notify_user(
            bot, user.telegram_id, t(lang, "dispatch.chat_not_allowed", chat=h(title), name=h(spec.name)), reply_markup=markup
        )
        return

    async def clean() -> None:
        if not prefs.get("business.delete_commands"):
            return
        if info.can("can_delete_all_messages"):
            await ChatSender(bot, message.chat.id, business_connection_id=info.connection_id).delete([message.message_id])
        elif user.id not in _cmd_delete_warned:
            _cmd_delete_warned.add(user.id)
            await notify_user(bot, user.telegram_id, t(lang, "biz.cmd_not_deleted"))

    if not spec.turns_into_answer:
        await clean()
    before = await answering_modes(services.modes, user.id, message.chat.id)
    _, ctx = await services.dispatcher.dispatch(
        bot=bot, message=message, kind=ChatKind.BUSINESS, user=user, lang=lang, prefs=prefs, connection=info
    )
    if spec.turns_into_answer and not (ctx and ctx.extra.get("stays")):
        await clean()  # refused: the other person must not read the command
    after = await answering_modes(services.modes, user.id, message.chat.id)
    if text := tip(services.registry, lang, title, before, after):
        await notify_user(bot, user.telegram_id, text)


_bull_last: RecentDict[tuple[int, int], float] = RecentDict(20_000)
_told_not_deleted: RecentDict[tuple[int, int], float] = RecentDict(10_000)
NOT_DELETED_NOTICE = 600.0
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
            services.auto_answers.note(chat_id, phrase)
            await sender.send_text(phrase)
    except SEND_ERRORS as exc:
        logger.warning("bull auto-reply failed: %s", exc)
    except Exception:
        logger.exception("bull auto-reply failed")


async def _muted(services: Services, user_id: int, chat_id: int) -> bool:
    return await _timed_mode(services, user_id, chat_id, MUTE)


async def _timed_mode(services: Services, user_id: int, chat_id: int, feature: str) -> bool:
    def is_over(config: dict[str, Any]) -> bool:
        until = config.get("until")
        return until is not None and until <= time.time()

    enabled, config = await services.modes.active(user_id, chat_id, feature)
    if enabled and is_over(config):
        # Checked again while saving: the owner may have just switched it on anew.
        await services.modes.change(user_id, chat_id, feature, lambda _, now: (False, {}) if is_over(now) else None)
        return False
    return enabled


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
    left = await services.pro.until(user.id) - time.time()  # an admin needs no Pro
    cache[info.user_id] = now + (min(OWNER_CHECK_TTL, left) if left > 0 else OWNER_CHECK_TTL)
    return True


async def _delete_reason(services: Services, user_id: int, message: Message, outgoing: bool, edited: bool) -> str | None:
    """Why this message must go: a mute, swearing, a sticker or GIF, or a forbidden word.

    An edited message may be older than the mute: only its words count.
    """
    chat_id = message.chat.id
    text = message.text or message.caption
    if outgoing and (message.sender_business_bot is not None or (text or "").lstrip().startswith(".")):
        return None  # what the bot sent for the owner, and the owner's commands
    if not outgoing and not edited and await _muted(services, user_id, chat_id):
        return MUTE
    enabled, config = await services.modes.active(user_id, chat_id, ANTIMAT)
    if enabled and (not outgoing or config.get("own")) and has_profanity(text):
        return ANTIMAT
    if is_sticker_or_gif(message):
        enabled, config = await services.modes.active(user_id, chat_id, ANTIGIF)
        if enabled and (not outgoing or config.get("own")):
            return ANTIGIF
    if not outgoing:
        enabled, config = await services.modes.active(user_id, chat_id, BAN)
        if enabled and find_banned(text, config.get("words", [])):
            return BAN
    return None


async def _tell_not_deleted(services: Services, bot: Bot, info: ConnectionInfo, message: Message, reason: str) -> None:
    """The owner switched on deleting and it does not work: say so, at most once in ten minutes for a chat."""
    key, now = (info.user_id, message.chat.id), time.monotonic()
    if now < _told_not_deleted.get(key, 0.0):
        return
    _told_not_deleted[key] = now + NOT_DELETED_NOTICE
    logger.warning("%s: not deleted, right to delete: %s", reason, info.can("can_delete_all_messages"))
    context = await owner_context(services, info)
    if context is not None:
        user, _, lang = context
        await notify_user(bot, user.telegram_id, t(lang, "delete.failed", chat=h(chat_title(message.chat))))


async def _fast_delete(
    services: Services, bot: Bot, info: ConnectionInfo, message: Message, outgoing: bool, *, edited: bool = False
) -> bool:
    """Mute and word filters run before anything else: no database writes, the message goes at once.

    True = the message was handled here (deleted, or muted without the right to delete).
    """
    user_id, chat_id = info.user_id, message.chat.id
    reason = await _delete_reason(services, user_id, message, outgoing, edited)
    if reason is None or not await _owner_may_use(services, info):
        return False
    if not await services.business.is_chat_allowed(user_id, chat_id):
        return False  # the owner told GHOSTBOX to ignore this chat
    if not info.can("can_delete_all_messages"):
        await _tell_not_deleted(services, bot, info, message, reason)
        return reason == MUTE
    try:
        await call_with_retry(
            lambda: bot.delete_business_messages(info.connection_id, [message.message_id]), max_flood_wait=30, limiter=None
        )
    except (TelegramAPIError, FloodWaitTooLong) as exc:
        logger.warning("%s delete failed: %s", reason, exc)
        await _tell_not_deleted(services, bot, info, message, reason)
        return reason == MUTE
    if reason in {ANTIMAT, ANTIGIF, BAN}:
        await services.modes.change(user_id, chat_id, reason, lambda on, now: (on, {**now, "count": int(now.get("count", 0)) + 1}))
    return True


async def _keep(services: Services, info: ConnectionInfo, message: Message, outgoing: bool, with_media: bool) -> None:
    """Save the message. A failure (a full disk, a busy database) must not stop echo, ghost mode and the rest."""
    try:
        await services.store.store(
            user_id=info.user_id, connection_id=info.connection_id, message=message, is_outgoing=outgoing, with_media=with_media
        )
    except SQLAlchemyError:
        logger.exception("message not saved")


async def _count_down(services: Services, user_id: int, chat_id: int) -> tuple[bool, int | None] | None:
    """`.warn`: one message of the other person less; after the last one the chat is muted until `.unmute`.

    Returns whether it was the last one and which message in the chat shows the number, None without a warning.
    """

    def one_less(on: bool, config: dict[str, Any]) -> tuple[bool, dict[str, Any]] | None:
        left = int(config.get("count", 1)) - 1
        return None if not on else (True, {**config, "count": left}) if left > 0 else (False, {})

    async with services.warn.counting.of((user_id, chat_id)):
        if not await services.modes.is_active(user_id, chat_id, WARN):
            return None
        was_on, config = await services.modes.change(user_id, chat_id, WARN, one_less)
        if not was_on:
            return None
        last = int(config.get("count", 1)) <= 1
        if last:
            await services.modes.set(user_id, chat_id, MUTE, True, {"until": None})
        return last, config.get("message")


async def _muted_by_partner(services: Services, owner_telegram_id: int, chat_id: int) -> bool:
    """The other person uses GHOSTBOX too and has muted the owner here. A private chat has the id of the other person."""
    partner = await services.users.get_by_telegram_id(chat_id)
    if partner is None or not await _muted(services, partner.id, owner_telegram_id):
        return False
    return await services.pro.has_access(partner.id, partner.telegram_id)


async def _keep_for_return(services: Services, user_id: int, message: Message) -> None:
    """`.nodelete`. Not in a chat where the owner's messages vanish by themselves: the bot deletes them on purpose."""
    chat_id = message.chat.id
    if await services.modes.is_active(user_id, chat_id, NODELETE) and not await services.modes.is_active(user_id, chat_id, VANISH):
        services.nodelete.keep(user_id, message)


async def _replace(services: Services, bot: Bot, info: ConnectionInfo, user: User, message: Message, prefs: Prefs, lang: str) -> bool:
    """True = something else is being made of this message, and it goes when that is sent."""
    if not info.can("can_reply") or not info.can("can_delete_all_messages"):
        return False
    sender = ChatSender(bot, message.chat.id, business_connection_id=info.connection_id, max_flood_wait=30)

    async def done(sent: Message) -> None:
        await sender.delete([message.message_id])
        await services.ghost.schedule_vanish(user.id, info, sent)

    async def failed() -> None:
        if prefs.keeps_in(message.chat.id):
            await _keep(services, info, message, True, with_media=bool(prefs.get("storage.media")))
        await services.ghost.schedule_vanish(user.id, info, message)

    return await remake(services, user, message, sender, lang, done=done, failed=failed)


@router.business_message()
async def on_business_message(message: Message, bot: Bot, services: Services) -> None:
    if not message.business_connection_id:
        return
    # Joined before the first `await`: an edit or a deletion of this message waits until it is saved.
    with services.order.join(message.business_connection_id, message.chat.id, message.message_id) as turn:
        await _on_message(message, bot, services, turn)


async def _on_message(message: Message, bot: Bot, services: Services, turn: Turn) -> None:
    await turn.wait()
    info = await services.business.get(str(message.business_connection_id))
    if info is None or not info.is_enabled:
        return
    outgoing = _is_outgoing(message, info)
    if not outgoing:
        await stop_spam_on_request(services, bot, info, message)
    if await _fast_delete(services, bot, info, message, outgoing):
        return
    context = await owner_context(services, info)
    if context is None:
        return
    user, prefs, lang = context
    paid = await services.pro.has_access(user.id, user.telegram_id)
    chat = await services.business.touch_chat(info, message.chat)

    by_hand = outgoing and message.sender_business_bot is None  # typed by the owner, not sent by a bot for them
    if by_hand and (spec := _command(services, message)) is not None:
        turn.done()  # commands are not saved, and some of them run for a long time
        await _run_command(services, bot, message, spec, info, user, prefs, lang, chat.is_allowed)
        return
    if by_hand:
        await services.afk.owner_wrote(user.id, user.telegram_id, prefs, lang, message)
    if not chat.is_allowed or not paid:
        return  # chats the owner did not allow, or the trial is over without Pro
    warned = None if outgoing or is_from_bot(message) else await _count_down(services, user.id, message.chat.id)
    if warned is None and not outgoing and await _muted(services, user.id, message.chat.id):
        # It came together with the last message `.warn` allowed: the mute was not there yet when this one was looked at.
        if await _fast_delete(services, bot, info, message, outgoing):
            return
    if not message.sender_business_bot:
        await services.recap.count(user.id, prefs, message, outgoing)
    if by_hand and await _replace(services, bot, info, user, message, prefs, lang):
        for speaker in (services.role_mode, services.twin_mode):
            speaker.forget(user.id, message.chat.id)
        return  # not saved: something else takes its place
    services.context_cache.note_id(user.id, message.chat.id, message.message_id)
    if prefs.keeps_in(message.chat.id):
        await _keep(services, info, message, outgoing, with_media=bool(prefs.get("storage.media")))
    if by_hand:
        await _keep_for_return(services, user.id, message)
    turn.done()  # saved: from here on everything talks to Telegram and may take its time

    if warned is not None:
        last, shown_in = warned
        sender = ChatSender(bot, message.chat.id, business_connection_id=info.connection_id, max_flood_wait=30 if last else WARN_FLOOD_WAIT)
        if last:
            await notify_user(bot, user.telegram_id, t(lang, "warn.muted", chat=h(chat.title or "")))
            await services.warn.end(user.id, sender, lang, shown_in, muted=True)
        else:
            await services.warn.update(user.id, sender, lang, shown_in)
    if by_hand:
        for speaker in (services.role_mode, services.twin_mode):  # the owner answers: the AI must not talk over them
            speaker.forget(user.id, message.chat.id)
        await services.ghost.schedule_vanish(user.id, info, message)
        if info.can("can_reply") and await services.modes.is_active(user.id, message.chat.id, PIKMI):
            sender = ChatSender(bot, message.chat.id, business_connection_id=info.connection_id, max_flood_wait=FLOOD_WAIT)
            if (cuter := await services.pikmi.on_outgoing(sender, message, lang)) is not None:
                await _keep_for_return(services, user.id, cuter)  # the archive and the AI keep the words as they were typed
    if not outgoing:
        await watch_incoming(services.modes, bot, user.id, user.telegram_id, message, lang)
        if await services.modes.is_active(user.id, message.chat.id, GHOST):
            try:
                await services.ghost.copy_to_owner(user.telegram_id, chat.title, message, lang)
            except (TelegramAPIError, FloodWaitTooLong) as exc:
                logger.warning("ghost copy failed: %s", exc)

    cached = _cached(message, outgoing)
    services.context_cache.add(user.id, message.chat.id, cached)

    if outgoing or is_from_bot(message) or services.auto_answers.take(info.owner_telegram_id, message):
        return  # the automatic modes only react to the other person, and not to what GHOSTBOX wrote for them
    if not info.can("can_reply"):
        return
    sender = ChatSender(bot, message.chat.id, business_connection_id=info.connection_id, max_flood_wait=30)
    known = await services.keywords.on_incoming(user.id, prefs, sender, message)
    if await services.afk.on_incoming(user.id, prefs, lang, sender, message, chat.title, answered=known) or known:
        return
    if await _timed_mode(services, user.id, message.chat.id, BULL):
        task = asyncio.create_task(_bull_reply(services, bot, info, user.id, message.chat.id, prefs))
        _bull_tasks.add(task)
        task.add_done_callback(_bull_tasks.discard)
    if await services.modes.is_active(user.id, message.chat.id, ECHO):
        sender = ChatSender(bot, message.chat.id, business_connection_id=info.connection_id, max_flood_wait=30)
        await services.echo.handle_incoming(user.id, sender, message)
    role_on = await services.modes.is_active(user.id, message.chat.id, ROLE)
    # A character speaks alone: two different answers of the AI to one message make no sense.
    twin_on = not role_on and await services.modes.is_active(user.id, message.chat.id, TWIN)
    sokrat_on = not (role_on or twin_on) and await services.modes.is_active(user.id, message.chat.id, SOKRAT)
    roast_on = await services.modes.is_active(user.id, message.chat.id, ROAST)
    rhyme_on = await services.modes.is_active(user.id, message.chat.id, RHYME)
    meme_on = await services.modes.is_active(user.id, message.chat.id, MEME)
    if cached.text and (sokrat_on or roast_on or meme_on or role_on or twin_on or rhyme_on):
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
        if role_on:
            services.role_mode.on_incoming(target, cached)
        if twin_on:
            services.twin_mode.on_incoming(target, cached)
        if rhyme_on:
            services.rhyme_mode.on_incoming(target, cached)


@router.edited_business_message()
async def on_business_edit(message: Message, bot: Bot, services: Services) -> None:
    if not message.business_connection_id:
        return
    with services.order.join(message.business_connection_id, message.chat.id, message.message_id) as turn:
        await _on_edit(message, bot, services, turn)


async def _on_edit(message: Message, bot: Bot, services: Services, turn: Turn) -> None:
    await turn.wait()
    if message.sender_business_bot is not None and message.sender_business_bot.id == bot.id:
        return  # a frame of `.anim`: nobody has edited anything
    if services.pikmi.is_own_edit(message):
        return
    info = await services.business.get(str(message.business_connection_id))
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
    if await _fast_delete(services, bot, info, message, outgoing, edited=True):
        return  # a harmless message turned into one that the owner does not want here
    text = message_text(message)
    if text:
        services.context_cache.update_text(user.id, message.chat.id, message.message_id, text)

    if outgoing and message.sender_business_bot is None:
        await _keep_for_return(services, user.id, message)
    if prefs.keeps_in(message.chat.id):
        result = await services.store.record_edit(user.id, message)
        turn.done()
        notify = prefs.antidelete_in(message.chat.id) and prefs.get("antidelete.edits") and (not outgoing or prefs.get("antidelete.own"))
        if result is not None and notify:
            await services.antidelete.notify_edited(
                owner_telegram_id=user.telegram_id, lang=lang, chat_title=chat_title(message.chat), result=result
            )
    if not outgoing and info.can("can_reply") and await services.modes.is_active(user.id, message.chat.id, ECHO):
        await services.echo.handle_edit(ChatSender(bot, message.chat.id, business_connection_id=info.connection_id), message)


@router.deleted_business_messages()
async def on_business_deleted(event: BusinessMessagesDeleted, bot: Bot, services: Services) -> None:
    await services.order.settled(event.business_connection_id, event.chat.id, event.message_ids)
    info = await services.business.get(event.business_connection_id)
    if info is None:
        return
    context = await owner_context(services, info)
    if context is None:
        return
    user, prefs, lang = context
    services.context_cache.forget_ids(user.id, event.chat.id, event.message_ids)
    if not await services.pro.has_access(user.id, user.telegram_id):
        return
    if not await services.business.is_chat_allowed(user.id, event.chat.id):
        return
    ours = {i for i in event.message_ids if services.store.take_own_deletion(user.id, event.chat.id, i)}
    back = services.nodelete.take(user.id, event.chat.id, set(event.message_ids) - ours)
    back_on = info.is_enabled and info.can("can_reply") and await services.modes.is_active(user.id, event.chat.id, NODELETE)
    if back and back_on and not await _muted_by_partner(services, user.telegram_id, event.chat.id):
        sender = ChatSender(bot, event.chat.id, business_connection_id=info.connection_id, max_flood_wait=30)
        if returned := await services.nodelete.bring_back(user.id, sender, event.chat.id, lang, back):
            await services.modes.change(
                user.id, event.chat.id, NODELETE, lambda on, now: (on, {**now, "count": int(now.get("count", 0)) + returned})
            )
    if not prefs.keeps_in(event.chat.id):
        return
    rows = await services.store.mark_deleted(user.id, event.chat.id, list(event.message_ids))
    rows = [r for r in rows if r.message_id not in ours]
    if rows and prefs.antidelete_in(event.chat.id):
        if caught := sum(not r.is_outgoing for r in rows):
            await services.settings.change(user.id, "antidelete.caught", lambda now: now + caught)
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
