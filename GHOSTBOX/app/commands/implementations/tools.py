"""Tools: .ghost/.unghost, .stop, .help."""

from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup

from app.commands.context import CommandContext
from app.commands.errors import UsageError
from app.commands.implementations.automation import ALL
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature
from app.keyboards.common import PRIMARY, url_btn
from app.ui.texts import command_details, command_list
from app.utils.formatting import split_text

TELEGRAM_SETTINGS_URL = "tg://settings"


def settings_markup(ctx: CommandContext) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[url_btn(ctx.t("ghost.btn_settings"), TELEGRAM_SETTINGS_URL, PRIMARY)]])


async def _reply_with_settings_button(ctx: CommandContext, text: str) -> None:
    try:
        await ctx.reply(text, reply_markup=settings_markup(ctx))
    except TelegramBadRequest:
        # Some clients/servers reject tg:// links in buttons — the text alone still helps.
        await ctx.reply(text)


async def ghost(ctx: CommandContext, _: None) -> None:
    await _reply_with_settings_button(ctx, ctx.t("ghost.text"))


async def unghost(ctx: CommandContext, _: None) -> None:
    await _reply_with_settings_button(ctx, ctx.t("unghost.text"))


async def stop(ctx: CommandContext, _: None) -> None:
    handles = await ctx.services.tasks.cancel_where(ctx.user.id, status="cancelled")
    await ctx.services.audit.log(ctx.user.id, "stop", count=len(handles))
    await ctx.reply(ctx.t("stop.done", count=len(handles)) if handles else ctx.t("stop.none"))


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
    registry.add_feature(Feature("ghost", Category.TOOLS, "👻", ("ghost", "unghost"), order=10))
    registry.add_feature(Feature("stop", Category.TOOLS, "⛔", ("stop",), order=20))
    registry.add_feature(Feature("help", Category.TOOLS, "📖", ("help",), order=30))
    registry.add(CommandSpec("ghost", "ghost", ghost, ALL, parse=no_args))
    registry.add(CommandSpec("unghost", "ghost", unghost, ALL, parse=no_args))
    registry.add(CommandSpec("stop", "stop", stop, ALL, parse=no_args, toggleable=False))
    registry.add(CommandSpec("help", "help", help_, ALL, parse=parse_help, toggleable=False))
