"""AI: .roast/.unroast, .meme/.unmeme, .sokrat/.unsokrat."""

from __future__ import annotations

import asyncio
import contextlib

from app.commands.context import CommandContext
from app.commands.errors import CommandError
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
    if ctx.kind is ChatKind.BUSINESS and text is None and ctx.message.reply_to_message is None:
        # In a personal chat a bare `.roast` turns on auto-roast: every new partner message gets a roast.
        await services.roast_mode.enable(ctx.user.id, ctx.chat_id)
        await ctx.reply(ctx.t("roast.enabled", chat=h(ctx.chat_title)))
        return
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


def parse_sokrat(parsed: ParsedCommand) -> None:
    """`.sokrat` takes nothing: the tone is picked automatically (old `.sokrat 3` still just turns it on)."""
    return None


async def sokrat(ctx: CommandContext, _: None) -> None:
    service = ctx.services.sokrat
    if not await ctx.services.ai.is_available(ctx.user.id):
        raise CommandError("dispatch.need_ai")
    config = await service.enable(ctx.user.id, ctx.chat_id)
    await ctx.reply(ctx.t("sokrat.enabled", chat=h(ctx.chat_title), style=h(service.style_label(config.get("style"), ctx.lang))))


async def unroast(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.roast_mode.disable(ctx.user.id, ctx.chat_id):
        raise CommandError("roast.already_off")
    await ctx.reply(ctx.t("roast.disabled", chat=h(ctx.chat_title)))


async def meme(ctx: CommandContext, _: None) -> None:
    await ctx.services.meme_mode.enable(ctx.user.id, ctx.chat_id)
    await ctx.reply(ctx.t("meme.enabled", chat=h(ctx.chat_title)))


async def unmeme(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.meme_mode.disable(ctx.user.id, ctx.chat_id):
        raise CommandError("meme.already_off")
    await ctx.reply(ctx.t("meme.disabled", chat=h(ctx.chat_title)))


async def unsokrat(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.sokrat.disable(ctx.user.id, ctx.chat_id):
        raise CommandError("sokrat.already_off")
    await ctx.reply(ctx.t("sokrat.disabled", chat=h(ctx.chat_title)))


def register(registry: CommandRegistry, style_count: int) -> None:
    registry.add_feature(Feature("roast", Category.AI, "🔥", ("roast", "unroast"), order=10))
    registry.add_feature(Feature("meme", Category.AI, "🖼", ("meme", "unmeme"), order=15))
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
    registry.add(CommandSpec("unroast", "roast", unroast, PERSONAL, parse=no_args, toggleable=False))
    business = frozenset({ChatKind.BUSINESS})
    registry.add(CommandSpec("meme", "meme", meme, business, parse=no_args, sends_to_chat=True))
    registry.add(CommandSpec("unmeme", "meme", unmeme, business, parse=no_args, toggleable=False))
    registry.add(CommandSpec("sokrat", "sokrat", sokrat, PERSONAL, parse=parse_sokrat, sends_to_chat=True))
    registry.add(CommandSpec("unsokrat", "sokrat", unsokrat, PERSONAL, parse=no_args, toggleable=False))
