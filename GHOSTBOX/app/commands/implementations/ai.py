"""AI: .roast, .sokrat/.unsokrat."""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import ALL, PERSONAL
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.integrations.telegram import ChatSender
from app.utils.formatting import h, split_text


def parse_roast(parsed: ParsedCommand) -> str | None:
    text = parsed.raw_args.strip()
    if len(text) >= 2 and text[0] in '"«“„' and parsed.tokens and parsed.tokens[0].quoted and len(parsed.tokens) == 1:
        text = parsed.tokens[0].value
    return text or None


async def _typing(sender: ChatSender) -> None:
    with contextlib.suppress(asyncio.CancelledError):
        while True:
            try:
                await sender.send_action("typing")
            except Exception:
                return
            await asyncio.sleep(4.5)


async def roast(ctx: CommandContext, text: str | None) -> None:
    services = ctx.services
    material = await services.roast.collect(user_id=ctx.user.id, kind=ctx.kind.value, message=ctx.message, explicit_text=text)
    if not material.enough:
        raise CommandError("roast.no_context")
    typing = asyncio.create_task(_typing(ctx.sender))
    try:
        result = await services.roast.generate(ctx.user.id, material, profanity=bool(ctx.prefs.get("ai.profanity")))
    finally:
        typing.cancel()
    reply_to = ctx.message.reply_to_message
    for index, part in enumerate(split_text(result)):
        if ctx.kind is ChatKind.GROUP and reply_to is not None and index == 0:
            await ctx.bot.send_message(chat_id=ctx.chat_id, text=part, parse_mode=None, reply_to_message_id=reply_to.message_id)
        else:
            await ctx.sender.send_text(part)
    await services.audit.log(ctx.user.id, "roast", kind=ctx.kind.value, chat_id=ctx.chat_id, snippets=len(material.snippets))


@dataclass(frozen=True)
class SokratArgs:
    list_only: bool
    style: int | None


def make_sokrat_parser(style_count: int):  # type: ignore[no-untyped-def]
    def parse(parsed: ParsedCommand) -> SokratArgs:
        values = [t.value.lower() for t in parsed.tokens]
        if not values:
            return SokratArgs(False, None)
        if len(values) > 1:
            raise UsageError("usage.too_many_args")
        if values[0] in {"list", "список", "styles", "стили"}:
            return SokratArgs(True, None)
        if values[0] in {"random", "случайный"}:
            return SokratArgs(False, None)
        if values[0].isdigit() and 1 <= int(values[0]) <= style_count:
            return SokratArgs(False, int(values[0]))
        raise UsageError("usage.style")

    return parse


async def sokrat(ctx: CommandContext, args: SokratArgs) -> None:
    service = ctx.services.sokrat
    if args.list_only:
        await ctx.reply(service.styles_text(ctx.lang))
        return
    if not await ctx.services.ai.is_available(ctx.user.id):
        raise CommandError("dispatch.need_ai")
    config = await service.enable(ctx.user.id, ctx.chat_id, args.style)
    await ctx.reply(ctx.t("sokrat.enabled", chat=h(ctx.chat_title), style=h(service.style_label(config.get("style"), ctx.lang))))


async def unsokrat(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.sokrat.disable(ctx.user.id, ctx.chat_id):
        raise CommandError("sokrat.already_off")
    await ctx.reply(ctx.t("sokrat.disabled", chat=h(ctx.chat_title)))


def register(registry: CommandRegistry, style_count: int) -> None:
    registry.add_feature(Feature("roast", Category.AI, "🔥", ("roast",), order=10))
    registry.add_feature(Feature("sokrat", Category.AI, "🏛", ("sokrat", "unsokrat"), order=20))
    registry.add(
        CommandSpec(
            "roast",
            "roast",
            roast,
            ALL,
            parse=parse_roast,
            requirements=frozenset({Requirement.AI}),
            sends_to_chat=True,
            cooldown=30,
        )
    )
    registry.add(CommandSpec("sokrat", "sokrat", sokrat, PERSONAL, parse=make_sokrat_parser(style_count), sends_to_chat=True))
    registry.add(CommandSpec("unsokrat", "sokrat", unsokrat, PERSONAL, parse=no_args, toggleable=False))
