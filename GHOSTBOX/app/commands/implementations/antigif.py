""".antigif / .unantigif: delete stickers and GIFs in a Business chat."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import UsageError
from app.commands.implementations.common import ALL_WORDS, no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.chat_modes import ANTIGIF
from app.utils.formatting import h

BUSINESS = frozenset({ChatKind.BUSINESS})


def parse_antigif(parsed: ParsedCommand) -> bool:
    """True = also the owner's own stickers and GIFs."""
    values = [t.value.lower() for t in parsed.tokens]
    if not values:
        return False
    if len(values) == 1 and values[0] in ALL_WORDS:
        return True
    raise UsageError("usage.antigif")


async def antigif(ctx: CommandContext, own: bool) -> None:
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        await ctx.reply_dm(ctx.t("antigif.no_rights"))
        return
    await ctx.services.modes.change(ctx.user.id, ctx.chat_id, ANTIGIF, lambda _, config: (True, {**config, "own": own}))
    await ctx.reply_dm(ctx.t("antigif.on_all" if own else "antigif.on", chat=h(ctx.chat_title)))


async def unantigif(ctx: CommandContext, _: None) -> None:
    enabled, config = await ctx.services.modes.change(ctx.user.id, ctx.chat_id, ANTIGIF, lambda *_: (False, {}))
    if enabled:
        await ctx.reply_dm(ctx.t("antigif.off", chat=h(ctx.chat_title), count=int(config.get("count", 0))))
    else:
        await ctx.reply_dm(ctx.t("antigif.not_on", chat=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("antigif", Category.TOOLS, "🚯", ("antigif", "unantigif"), order=7))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("antigif", "antigif", antigif, BUSINESS, parse=parse_antigif, requirements=needs))
    registry.add(
        CommandSpec("unantigif", "antigif", unantigif, BUSINESS, parse=no_args, requirements=needs, toggleable=False, turns_off=True)
    )
