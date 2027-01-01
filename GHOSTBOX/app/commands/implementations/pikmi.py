""".pikmi: the owner's own messages turn cute. The same command turns it off."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.implementations.common import no_args
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.chat_modes import PIKMI
from app.utils.formatting import h

BUSINESS = frozenset({ChatKind.BUSINESS})


async def pikmi(ctx: CommandContext, _: None) -> None:
    if ctx.connection is None or not ctx.connection.can("can_reply"):
        await ctx.reply_dm(ctx.t("dispatch.need_reply_right"))
        return
    was_on, _config = await ctx.services.modes.change(ctx.user.id, ctx.chat_id, PIKMI, lambda on, config: (not on, config))
    await ctx.reply_dm(ctx.t("pikmi.off" if was_on else "pikmi.on", chat=h(ctx.chat_title)))


async def unpikmi(ctx: CommandContext, _: None) -> None:
    was_on, _config = await ctx.services.modes.change(ctx.user.id, ctx.chat_id, PIKMI, lambda *_: (False, {}))
    await ctx.reply_dm(ctx.t("pikmi.off" if was_on else "pikmi.not_on", chat=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature(PIKMI, Category.TOOLS, "❤️", ("pikmi", "unpikmi"), order=10))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("pikmi", PIKMI, pikmi, BUSINESS, parse=no_args, requirements=needs))
    registry.add(CommandSpec("unpikmi", PIKMI, unpikmi, BUSINESS, parse=no_args, requirements=needs, toggleable=False, turns_off=True))
