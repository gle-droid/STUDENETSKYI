""".recap: the week of this chat in numbers, as a picture for both."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError
from app.commands.implementations.common import no_args
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature
from app.services.recap_service import MIN_MESSAGES, RECAP, first_word


async def recap(ctx: CommandContext, _: None) -> None:
    numbers = await ctx.services.recap.of_chat(ctx.user.id, ctx.chat_id, ctx.tz)
    if numbers is None or numbers.total < MIN_MESSAGES:
        raise CommandError("recap.few", n=numbers.total if numbers else 0, need=MIN_MESSAGES)
    names = (first_word(ctx.user.first_name or ctx.user.username or ""), first_word(ctx.chat_title))
    await ctx.sender.send_photo(await ctx.services.recap.picture(ctx.lang, numbers, names))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature(RECAP, Category.HUMOR, "📈", ("recap",), order=5))
    registry.add(CommandSpec("recap", RECAP, recap, frozenset({ChatKind.BUSINESS}), parse=no_args, sends_to_chat=True, cooldown=30.0))
