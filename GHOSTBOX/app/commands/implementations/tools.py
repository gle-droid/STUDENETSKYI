"""Tools: .stop, .help and .onesave."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import UsageError
from app.commands.implementations.automation import ALL
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.ui.texts import command_details, command_list
from app.utils.formatting import split_text
from app.utils.media import extract_media


async def stop(ctx: CommandContext, _: None) -> None:
    handles = await ctx.services.tasks.cancel_where(ctx.user.id, status="cancelled")
    await ctx.services.audit.log(ctx.user.id, "stop", count=len(handles))
    await ctx.reply(ctx.t("stop.done", count=len(handles)) if handles else ctx.t("stop.none"))


async def onesave(ctx: CommandContext, _: None) -> None:
    """Copy accessible media from the message this command replies to into the owner's private chat."""
    target = ctx.message.reply_to_message
    if target is None:
        await ctx.reply(ctx.t("onesave.reply_first"))
        return
    if extract_media(target) is None:
        await ctx.reply(ctx.t("onesave.no_media"))
        return
    # Use only media actually exposed in the Business update by Telegram.
    # This does not bypass view-once, protected-content or other access restrictions.
    await ctx.services.ghost.copy_to_owner(ctx.user.telegram_id, ctx.chat_title, target, ctx.lang)


def parse_help(parsed: ParsedCommand) -> str | None:
    if len(parsed.tokens) > 1:
        raise UsageError("usage.too_many_args")
    return parsed.tokens[0].value.lower().lstrip(".") if parsed.tokens else None


async def help_(ctx: CommandContext, name: str | None) -> None:
    registry, config = ctx.services.registry, ctx.services.config
    if name:
        text = command_details(ctx.lang, registry, name, config, ctx.prefs)
        if text is None:
            raise UsageError("usage.help_unknown")
    elif ctx.kind is ChatKind.GROUP:
        names = ", ".join(f"<code>.{s.name}</code>" for s in registry.commands() if ChatKind.GROUP in s.contexts)
        text = command_list(ctx.lang, registry, ChatKind.GROUP) + "\n\n" + ctx.t("help.group_note", commands=names)
    else:
        text = command_list(ctx.lang, registry)
    for part in split_text(text):
        await ctx.reply(part)


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("onesave", Category.TOOLS, "💾", ("onesave",), order=10))
    registry.add_feature(Feature("stop", Category.TOOLS, "⛔", ("stop",), order=20))
    registry.add_feature(Feature("help", Category.TOOLS, "📖", ("help",), order=30))
    registry.add(
        CommandSpec(
            "onesave",
            "onesave",
            onesave,
            frozenset({ChatKind.BUSINESS}),
            parse=no_args,
            requirements=frozenset({Requirement.BUSINESS_CONNECTION}),
        )
    )
    registry.add(CommandSpec("stop", "stop", stop, ALL, parse=no_args, toggleable=False, turns_off=True))
    registry.add(CommandSpec("help", "help", help_, ALL, parse=parse_help, toggleable=False))
