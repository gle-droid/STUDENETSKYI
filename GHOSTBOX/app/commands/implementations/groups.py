""".mute/.unmute: restrict a group member, or silence the partner of a Business chat.

.warn/.unwarn: in a Business chat, a few more messages for the partner and then a mute without an end.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from app.commands.context import CommandContext
from app.commands.errors import UsageError
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.i18n import count
from app.services.chat_modes import WARN
from app.services.moderation_service import mention
from app.services.warn_service import warning
from app.utils.formatting import h
from app.utils.validators import Duration, DurationError, parse_duration

BUSINESS = frozenset({ChatKind.BUSINESS})
GROUP = frozenset({ChatKind.GROUP})
MUTE_CONTEXTS = frozenset({ChatKind.GROUP, ChatKind.BUSINESS})
MUTE = "mute"  # chat mode key for business chats
WARN_DEFAULT = 3
WARN_MAX = 100


@dataclass(frozen=True)
class MuteArgs:
    target: str | None  # None = the replied-to user
    duration: Duration
    reason: str | None
    implicit: bool = False  # no arguments given


def _looks_like_duration(value: str) -> bool:
    try:
        parse_duration(value)
    except DurationError:
        return False
    return True


def parse_mute(parsed: ParsedCommand) -> MuteArgs:
    values = [t.value for t in parsed.tokens]
    if not values:
        return MuteArgs(None, Duration(None), None, implicit=True)
    target: str | None = None
    if not _looks_like_duration(values[0]) or values[0].startswith("@"):
        target, values = values[0], values[1:]
    if not values:
        raise UsageError("usage.duration")
    try:
        duration = parse_duration(values[0])
    except DurationError:
        raise UsageError("usage.duration") from None
    reason = " ".join(values[1:]).strip() or None
    return MuteArgs(target, duration, reason[:300] if reason else None)


def parse_unmute(parsed: ParsedCommand) -> str | None:
    values = [t.value for t in parsed.tokens]
    if len(values) > 1:
        raise UsageError("usage.too_many_args")
    return values[0] if values else None


async def _end_warning(ctx: CommandContext, *, muted: bool) -> bool:
    """Returns whether there was a warning."""
    was_on, config = await ctx.services.modes.change(ctx.user.id, ctx.chat_id, WARN, lambda *_: (False, {}))
    if was_on:
        await ctx.services.warn.end(ctx.user.id, ctx.sender, ctx.lang, config.get("message"), muted=muted)
    return was_on


async def _business_mute(ctx: CommandContext, args: MuteArgs) -> None:
    if args.target is not None:
        raise UsageError("usage.too_many_args")
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        await ctx.reply_dm(ctx.t("bmute.no_rights"))
        return
    until = None if args.duration.forever else int(time.time()) + (args.duration.seconds or 0)
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, MUTE, True, {"until": until})
    await _end_warning(ctx, muted=True)
    duration = ctx.services.moderation.describe(args.duration, ctx.lang)
    await ctx.reply_dm(ctx.t("bmute.done", chat=h(ctx.chat_title), duration=duration))


async def mute(ctx: CommandContext, args: MuteArgs) -> None:
    if ctx.is_business:
        await _business_mute(ctx, args)
        return
    if args.implicit:
        raise UsageError("usage.missing_args")
    service = ctx.services.moderation
    target = await service.resolve_target(ctx.message, args.target)
    actor = ctx.message.from_user.id if ctx.message.from_user and ctx.message.sender_chat is None else None
    await service.mute(chat_id=ctx.chat_id, actor_id=actor, target=target, duration=args.duration, reason=args.reason)
    duration = service.describe(args.duration, ctx.lang)
    if args.reason:
        await ctx.reply(ctx.t("mute.done_reason", user=mention(target), duration=duration, reason=h(args.reason)))
    else:
        await ctx.reply(ctx.t("mute.done", user=mention(target), duration=duration))


async def unmute(ctx: CommandContext, raw: str | None) -> None:
    if ctx.is_business:
        was = await ctx.services.modes.is_enabled(ctx.user.id, ctx.chat_id, MUTE)
        await ctx.services.modes.set(ctx.user.id, ctx.chat_id, MUTE, False, {})
        await ctx.reply_dm(ctx.t("bmute.off" if was else "bmute.not_on", chat=h(ctx.chat_title)))
        return
    service = ctx.services.moderation
    target = await service.resolve_target(ctx.message, raw)
    had_record = await service.unmute(chat_id=ctx.chat_id, target=target)
    await ctx.reply(ctx.t("mute.unmuted" if had_record else "mute.not_muted", user=mention(target)))


def parse_warn(parsed: ParsedCommand) -> int:
    values = [t.value for t in parsed.tokens]
    if not values:
        return WARN_DEFAULT
    if len(values) > 1 or not values[0].isdecimal() or not 1 <= int(values[0]) <= WARN_MAX:
        raise UsageError("usage.warn", max=WARN_MAX)
    return int(values[0])


async def warn(ctx: CommandContext, messages: int) -> None:
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        await ctx.reply_dm(ctx.t("bmute.no_rights"))
        return
    sent = await ctx.sender.send_text(warning(ctx.lang, messages))
    await _end_warning(ctx, muted=False)
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, MUTE, False, {})
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, WARN, True, {"count": messages, "message": sent.message_id})
    await ctx.reply_dm(ctx.t("warn.on", chat=h(ctx.chat_title), left=count(ctx.lang, "message", messages)))


async def unwarn(ctx: CommandContext, _: None) -> None:
    was_on = await _end_warning(ctx, muted=False)
    await ctx.reply_dm(ctx.t("warn.off" if was_on else "warn.not_on", chat=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("mute", Category.TOOLS, "🔇", ("mute", "unmute"), order=5))
    restrict = frozenset({Requirement.GROUP_RESTRICT})
    registry.add(CommandSpec("mute", "mute", mute, MUTE_CONTEXTS, parse=parse_mute, group_requirements=restrict))
    registry.add(
        CommandSpec(
            "unmute", "mute", unmute, MUTE_CONTEXTS, parse=parse_unmute, group_requirements=restrict, toggleable=False, turns_off=True
        )
    )
    registry.add_feature(Feature(WARN, Category.TOOLS, "⚠️", ("warn", "unwarn"), order=5))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("warn", WARN, warn, BUSINESS, parse=parse_warn, requirements=needs, sends_to_chat=True))
    registry.add(CommandSpec("unwarn", WARN, unwarn, BUSINESS, parse=no_args, requirements=needs, toggleable=False, turns_off=True))
