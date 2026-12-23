"""Messages and archives: .antidelete, .antichat."""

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
    if action == "status":
        async with ctx.services.db.session() as s:
            count = await MessageRepo(s).count(ctx.user.id)
        await ctx.reply(
            ctx.t(
                "antidelete.status",
                state=ctx.t("on" if ctx.prefs.get("antidelete.enabled") else "off"),
                count=count,
                days=ctx.prefs.get("storage.retention_days"),
            )
        )
        return
    if action == "toggle":
        new_value = await settings.toggle(ctx.user.id, "antidelete.enabled")
    else:
        new_value = await settings.set(ctx.user.id, "antidelete.enabled", action == "on")
    await ctx.services.audit.log(ctx.user.id, "antidelete", state=new_value)
    await ctx.reply(ctx.t("antidelete.on" if new_value else "antidelete.off"))


async def antichat(ctx: CommandContext, _: None) -> None:
    from app.handlers.antichat import show_chat_choice, show_options

    if ctx.kind is ChatKind.BUSINESS:
        await show_options(ctx.services, ctx.user, ctx.lang, ctx.user.telegram_id, ctx.chat_id, "all", True, edit=None)
    else:
        await show_chat_choice(ctx.services, ctx.user, ctx.lang, ctx.message.chat.id, edit=None)


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("antidelete", Category.MESSAGES, "🗑", ("antidelete",), order=10))
    registry.add_feature(Feature("antichat", Category.MESSAGES, "📦", ("antichat",), order=20))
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
