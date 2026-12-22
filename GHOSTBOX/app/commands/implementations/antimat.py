""".antimat / .unantimat: delete messages with swear words in a Business chat."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import UsageError
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.chat_modes import ANTIMAT
from app.utils.formatting import h

BUSINESS = frozenset({ChatKind.BUSINESS})
ALL_WORDS = {"all", "все", "всё"}


def parse_antimat(parsed: ParsedCommand) -> bool:
    """True = also the owner's own messages."""
    values = [t.value.lower() for t in parsed.tokens]
    if not values:
        return False
    if len(values) == 1 and values[0] in ALL_WORDS:
        return True
    raise UsageError("usage.antimat")


async def antimat(ctx: CommandContext, own: bool) -> None:
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        await ctx.reply_dm(ctx.t("antimat.no_rights"))
        return
    _, config = await ctx.services.modes.get(ctx.user.id, ctx.chat_id, ANTIMAT)
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, ANTIMAT, True, {"own": own, "count": int(config.get("count", 0))})
    await ctx.reply_dm(ctx.t("antimat.on_all" if own else "antimat.on", chat=h(ctx.chat_title)))


async def unantimat(ctx: CommandContext, _: None) -> None:
    enabled, config = await ctx.services.modes.get(ctx.user.id, ctx.chat_id, ANTIMAT)
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, ANTIMAT, False, {})
    if enabled:
        await ctx.reply_dm(ctx.t("antimat.off", chat=h(ctx.chat_title), count=int(config.get("count", 0))))
    else:
        await ctx.reply_dm(ctx.t("antimat.not_on", chat=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("antimat", Category.TOOLS, "🧼", ("antimat", "unantimat"), order=6))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("antimat", "antimat", antimat, BUSINESS, parse=parse_antimat, requirements=needs))
    registry.add(CommandSpec("unantimat", "antimat", unantimat, BUSINESS, parse=no_args, requirements=needs))
