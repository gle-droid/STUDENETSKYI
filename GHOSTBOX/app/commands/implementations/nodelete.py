""".nodelete / .unnodelete: the owner's messages come back into the chat when the other person deletes them."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.implementations.common import no_args
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.chat_modes import NODELETE
from app.utils.formatting import h

BUSINESS = frozenset({ChatKind.BUSINESS})


async def nodelete(ctx: CommandContext, _: None) -> None:
    if ctx.connection is None or not ctx.connection.can("can_reply"):
        await ctx.reply_dm(ctx.t("dispatch.need_reply_right"))
        return
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, NODELETE, True)
    await ctx.reply_dm(ctx.t("nodelete.on", chat=h(ctx.chat_title)))


async def unnodelete(ctx: CommandContext, _: None) -> None:
    enabled, config = await ctx.services.modes.change(ctx.user.id, ctx.chat_id, NODELETE, lambda *_: (False, {}))
    ctx.services.nodelete.forget(ctx.user.id, ctx.chat_id)
    if enabled:
        await ctx.reply_dm(ctx.t("nodelete.off", chat=h(ctx.chat_title), count=int(config.get("count", 0))))
    else:
        await ctx.reply_dm(ctx.t("nodelete.not_on", chat=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature(NODELETE, Category.MESSAGES, "🔒", ("nodelete", "unnodelete"), order=15))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("nodelete", NODELETE, nodelete, BUSINESS, parse=no_args, requirements=needs))
    registry.add(
        CommandSpec("unnodelete", NODELETE, unnodelete, BUSINESS, parse=no_args, requirements=needs, toggleable=False, turns_off=True)
    )
