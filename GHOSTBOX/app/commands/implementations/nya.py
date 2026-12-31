""".nya: the owner's own messages turn cute. The same command turns it off, and it turns into the answer itself."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.implementations.common import no_args
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.integrations.telegram import SEND_ERRORS
from app.services.chat_modes import NYA
from app.utils.formatting import h

BUSINESS = frozenset({ChatKind.BUSINESS})


async def _tell(ctx: CommandContext, state: str) -> None:
    """In the chat, in place of the command; if that does not work, in the DM."""
    try:
        await ctx.sender.edit_text(ctx.message.message_id, ctx.t(f"nya.{state}"))
        ctx.extra["stays"] = True
    except SEND_ERRORS:
        await ctx.reply(ctx.t(f"nya.{state}"))


async def nya(ctx: CommandContext, _: None) -> None:
    if ctx.connection is None or not ctx.connection.can("can_reply"):
        await ctx.reply_dm(ctx.t("dispatch.need_reply_right"))
        return
    was_on, _config = await ctx.services.modes.change(ctx.user.id, ctx.chat_id, NYA, lambda on, config: (not on, config))
    await _tell(ctx, "off" if was_on else "on")


async def unnya(ctx: CommandContext, _: None) -> None:
    was_on, _config = await ctx.services.modes.change(ctx.user.id, ctx.chat_id, NYA, lambda *_: (False, {}))
    if was_on:
        await _tell(ctx, "off")
    else:
        await ctx.reply_dm(ctx.t("nya.not_on", chat=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature(NYA, Category.HUMOR, "❤️", ("nya", "unnya"), order=7))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("nya", NYA, nya, BUSINESS, parse=no_args, requirements=needs, turns_into_answer=True))
    registry.add(
        CommandSpec(
            "unnya",
            NYA,
            unnya,
            BUSINESS,
            parse=no_args,
            requirements=needs,
            toggleable=False,
            turns_off=True,
            turns_into_answer=True,
        )
    )
