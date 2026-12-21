""".ghost / .unghost: read a chat without opening it; make your own messages vanish."""

from __future__ import annotations

from dataclasses import dataclass

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.chat_modes import GHOST, VANISH
from app.services.ghost_service import MAX_VANISH, MIN_VANISH
from app.utils.formatting import h
from app.utils.validators import Duration, DurationError, format_duration, parse_duration

BUSINESS = frozenset({ChatKind.BUSINESS})
NEEDS = frozenset({Requirement.BUSINESS_CONNECTION})


@dataclass(frozen=True)
class GhostArgs:
    vanish_seconds: int | None  # None: ghost reading; a number: your messages vanish after that


def parse_ghost(parsed: ParsedCommand) -> GhostArgs:
    if not parsed.tokens:
        return GhostArgs(None)
    if len(parsed.tokens) > 1:
        raise UsageError("usage.too_many_args")
    try:
        duration = parse_duration(parsed.tokens[0].value)
    except DurationError:
        raise UsageError("usage.ghost_time") from None
    if duration.seconds is None or not MIN_VANISH <= duration.seconds <= MAX_VANISH:
        raise UsageError("usage.ghost_time")
    return GhostArgs(duration.seconds)


async def ghost(ctx: CommandContext, args: GhostArgs) -> None:
    chat = h(ctx.chat_title)
    if args.vanish_seconds is None:
        await ctx.services.modes.set(ctx.user.id, ctx.chat_id, GHOST, True, {})
        await ctx.services.audit.log(ctx.user.id, "ghost.on", chat_id=ctx.chat_id)
        read_right = ctx.connection is not None and ctx.connection.can("can_read_messages")
        note = "" if read_right else "\n\n" + ctx.t("ghost.no_read_right_note")
        await ctx.reply_dm(ctx.t("ghost.on", chat=chat) + note)
        return
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        raise CommandError("ghost.need_delete_right")
    _, config = await ctx.services.modes.get(ctx.user.id, ctx.chat_id, VANISH)
    await ctx.services.modes.set(
        ctx.user.id, ctx.chat_id, VANISH, True, {"delay": args.vanish_seconds, "pending": config.get("pending") or []}
    )
    await ctx.services.audit.log(ctx.user.id, "ghost.vanish_on", chat_id=ctx.chat_id, seconds=args.vanish_seconds)
    await ctx.reply_dm(ctx.t("ghost.vanish_on", chat=chat, time=format_duration(Duration(args.vanish_seconds), ctx.lang)))


async def unghost(ctx: CommandContext, _: None) -> None:
    reading = await ctx.services.modes.is_enabled(ctx.user.id, ctx.chat_id, GHOST)
    vanish = await ctx.services.modes.is_enabled(ctx.user.id, ctx.chat_id, VANISH)
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, GHOST, False, {})
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, VANISH, False, {})
    key = "ghost.off" if reading or vanish else "ghost.not_on"
    await ctx.reply_dm(ctx.t(key, chat=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("ghost", Category.MESSAGES, "👻", ("ghost", "unghost"), order=28))
    registry.add(CommandSpec("ghost", "ghost", ghost, BUSINESS, parse=parse_ghost, requirements=NEEDS))
    registry.add(CommandSpec("unghost", "ghost", unghost, BUSINESS, parse=no_args, requirements=NEEDS))
