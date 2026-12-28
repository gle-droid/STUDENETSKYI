"""Messages and archives: .antidelete, .antichat."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import UsageError
from app.commands.implementations.automation import PERSONAL
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.database.repositories import MessageRepo
from app.keyboards.common import catch_markup
from app.ui.texts import catch_done, catch_state

WORDS = {
    **dict.fromkeys(("here", "тут", "здесь"), "here"),
    **dict.fromkeys(("all", "все", "on", "вкл"), "all"),
    **dict.fromkeys(("off", "выкл"), "off"),
    **dict.fromkeys(("status", "статус"), "status"),
}


def parse_antidelete(parsed: ParsedCommand) -> str:
    values = [t.value.lower() for t in parsed.tokens]
    if not values:
        return "ask"
    if len(values) == 1 and values[0] in WORDS:
        return WORDS[values[0]]
    raise UsageError("usage.antidelete")


async def antidelete(ctx: CommandContext, action: str) -> None:
    here = ctx.chat_id if ctx.is_business else None
    if action == "status":
        async with ctx.services.db.session() as s:
            count = await MessageRepo(s).count(ctx.user.id)
        state = catch_state(ctx.lang, ctx.prefs)
        await ctx.reply(ctx.t("antidelete.status", state=state, count=count, days=ctx.prefs.get("storage.retention_days")))
        return
    if action == "ask" or (action == "here" and here is None):  # in the DM there is no "here"
        text = ctx.t("antidelete.ask", state=catch_state(ctx.lang, ctx.prefs))
        if here is None:
            text += "\n\n" + ctx.t("antidelete.ask_dm")
        await ctx.reply(text, reply_markup=catch_markup(ctx.lang, here, ctx.prefs.antidelete_any))
        return
    on = action != "off"
    one_chat = here if action == "here" or (not on and not ctx.prefs.antidelete_on) else None
    if not await ctx.services.catch_deleted(ctx.user, on, one_chat):
        await ctx.reply(ctx.t("pro.required", price=ctx.services.config.pro_price_stars))
        return
    prefs = await ctx.services.settings.prefs(ctx.user.id)
    await ctx.reply(catch_done(ctx.lang, prefs, on, ctx.chat_title if one_chat is not None else None))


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
