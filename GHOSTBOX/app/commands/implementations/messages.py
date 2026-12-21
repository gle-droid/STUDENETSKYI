"""Messages and archives: .antidelete, .antichat, .save."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import UsageError
from app.commands.implementations.automation import PERSONAL
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.database.repositories import MessageRepo


def parse_antidelete(parsed: ParsedCommand) -> str:
    values = [t.value.lower() for t in parsed.tokens]
    if not values:
        return "toggle"
    if len(values) == 1 and values[0] in {"on", "off", "status", "вкл", "выкл", "статус"}:
        return {"вкл": "on", "выкл": "off", "статус": "status"}.get(values[0], values[0])
    raise UsageError("usage.onoff")


async def antidelete(ctx: CommandContext, action: str) -> None:
    settings = ctx.services.settings
    enabled = bool(ctx.prefs.get("antidelete.enabled"))
    if action == "status":
        async with ctx.services.db.session() as s:
            count = await MessageRepo(s).count(ctx.user.id)
        await ctx.reply(
            ctx.t(
                "antidelete.status",
                state=ctx.t("on" if enabled else "off"),
                count=count,
                days=ctx.prefs.get("storage.retention_days"),
            )
        )
        return
    new_value = (not enabled) if action == "toggle" else action == "on"
    await settings.set(ctx.user.id, "antidelete.enabled", new_value)
    await ctx.services.audit.log(ctx.user.id, "antidelete", state=new_value)
    await ctx.reply(ctx.t("antidelete.on" if new_value else "antidelete.off"))


async def antichat(ctx: CommandContext, _: None) -> None:
    from app.handlers.antichat import show_chat_choice, show_options

    if ctx.kind is ChatKind.BUSINESS:
        await show_options(ctx.services, ctx.user, ctx.lang, ctx.user.telegram_id, ctx.chat_id, "all", True, edit=None)
    else:
        await show_chat_choice(ctx.services, ctx.user, ctx.lang, ctx.message.chat.id, edit=None)


async def save(ctx: CommandContext, _: None) -> None:
    """Copy the replied-to Business message into the owner's DM with GHOSTBOX."""
    replied = ctx.message.reply_to_message
    if replied is None:
        await ctx.reply(ctx.t("save.no_reply"))
        return
    if replied.has_protected_content:
        await ctx.reply(ctx.t("save.protected"))
        return
    if ctx.connection is None:
        await ctx.reply(ctx.t("save.unavailable"))
        return
    await ctx.bot.copy_message(
        chat_id=ctx.user.telegram_id,
        from_chat_id=ctx.chat_id,
        message_id=replied.message_id,
        business_connection_id=ctx.connection.connection_id,
    )
    await ctx.reply(ctx.t("save.done"))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("antidelete", Category.MESSAGES, "🗑", ("antidelete",), order=10))
    registry.add_feature(Feature("antichat", Category.MESSAGES, "📦", ("antichat",), order=20))
    registry.add_feature(Feature("save", Category.MESSAGES, "💾", ("save",), order=30))
    registry.add(
        CommandSpec(
            "antidelete",
            "antidelete",
            antidelete,
            PERSONAL,
            parse=parse_antidelete,
            requirements=frozenset({Requirement.BUSINESS_CONNECTION}),
        )
    )
    registry.add(CommandSpec("antichat", "antichat", antichat, PERSONAL, parse=no_args, cooldown=5))
    registry.add(
        CommandSpec(
            "save",
            "save",
            save,
            frozenset({ChatKind.BUSINESS}),
            parse=no_args,
            requirements=frozenset({Requirement.BUSINESS_CONNECTION}),
            cooldown=2,
        )
    )
