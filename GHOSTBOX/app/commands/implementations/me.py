"""`.me`: answers in the owner's own style, picked by the owner (see `app/services/me_service.py`)."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import UsageError
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.me_service import MAX_WISH
from app.utils.media import message_text


def parse_me(parsed: ParsedCommand) -> str:
    wish = " ".join(parsed.raw_args.split())
    if len(wish) > MAX_WISH:
        raise UsageError("usage.me_long", max=MAX_WISH)
    return wish


async def me(ctx: CommandContext, wish: str) -> None:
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


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("me", Category.AI, "🪞", ("me",), order=5))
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
