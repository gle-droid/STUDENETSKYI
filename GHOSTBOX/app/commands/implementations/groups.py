"""Group moderation: .mute, .unmute."""

from __future__ import annotations

from dataclasses import dataclass

from app.commands.context import CommandContext
from app.commands.errors import UsageError
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.moderation_service import mention
from app.utils.formatting import h
from app.utils.validators import Duration, DurationError, parse_duration

GROUP = frozenset({ChatKind.GROUP})


@dataclass(frozen=True)
class MuteArgs:
    target: str | None  # None = the replied-to user
    duration: Duration
    reason: str | None


def _looks_like_duration(value: str) -> bool:
    try:
        parse_duration(value)
    except DurationError:
        return False
    return True


def parse_mute(parsed: ParsedCommand) -> MuteArgs:
    values = [t.value for t in parsed.tokens]
    if not values:
        raise UsageError("usage.missing_args")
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


async def mute(ctx: CommandContext, args: MuteArgs) -> None:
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
    service = ctx.services.moderation
    target = await service.resolve_target(ctx.message, raw)
    had_record = await service.unmute(chat_id=ctx.chat_id, target=target)
    await ctx.reply(ctx.t("mute.unmuted" if had_record else "mute.not_muted", user=mention(target)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("mute", Category.GROUPS, "🔇", ("mute", "unmute"), order=10))
    restrict = frozenset({Requirement.GROUP_RESTRICT})
    registry.add(CommandSpec("mute", "mute", mute, GROUP, parse=parse_mute, requirements=restrict))
    registry.add(CommandSpec("unmute", "mute", unmute, GROUP, parse=parse_unmute, requirements=restrict))
