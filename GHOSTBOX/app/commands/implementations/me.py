"""`.me`: answers in the owner's own style. The owner picks one, or with `.me авто` the AI answers by itself."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.me_service import MAX_WISH, MIN_EXAMPLES
from app.utils.formatting import h
from app.utils.media import message_text

AUTO_WORDS = {"авто", "auto"}


def parse_me(parsed: ParsedCommand) -> str | None:
    """The hint for the answers; None = answer automatically from now on."""
    wish = " ".join(parsed.raw_args.split())
    if wish.lower() in AUTO_WORDS:
        return None
    if len(wish) > MAX_WISH:
        raise UsageError("usage.me_long", max=MAX_WISH)
    return wish


async def me(ctx: CommandContext, wish: str | None) -> None:
    if wish is None:
        if ctx.connection is None or not ctx.connection.can("can_reply"):
            raise CommandError("dispatch.need_reply_right")
        await ctx.services.me_mode.enable(ctx.user.id, ctx.chat_id)
        material = await ctx.services.me.collect(ctx.user.id, ctx.chat_id, 0)
        text = ctx.t("me_auto.enabled", chat=h(ctx.chat_title))
        if len(material.examples) < MIN_EXAMPLES:
            text += "\n\n" + ctx.t("me.few_examples")
        await ctx.reply_dm(text)
        return
    replied = ctx.message.reply_to_message
    text, markup = await ctx.services.me.prepare(
        ctx.user.id,
        ctx.chat_id,
        ctx.chat_title,
        ctx.lang,
        wish,
        about_id=replied.message_id if replied else 0,
        about=message_text(replied) if replied else None,
    )
    await ctx.reply_dm(text, reply_markup=markup)


async def unme(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.me_mode.disable(ctx.user.id, ctx.chat_id):
        raise CommandError("me_auto.already_off")
    await ctx.reply_dm(ctx.t("me_auto.disabled", chat=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("me", Category.AI, "🪞", ("me", "unme"), order=5))
    registry.add(
        CommandSpec(
            "me",
            "me",
            me,
            frozenset({ChatKind.BUSINESS}),
            parse=parse_me,
            requirements=frozenset({Requirement.BUSINESS_CONNECTION, Requirement.AI}),
            sends_to_chat=True,
            cooldown=5,
        )
    )
    registry.add(CommandSpec("unme", "me", unme, frozenset({ChatKind.BUSINESS}), parse=no_args, toggleable=False, turns_off=True))
