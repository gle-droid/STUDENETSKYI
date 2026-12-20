"""Automation: .spam/.unspam, .echo/.unecho, .print/.unprint."""

from __future__ import annotations

from dataclasses import dataclass

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.common import no_args, target_of
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.spam_service import MAX_TEXT_LENGTH
from app.services.task_manager import TaskConflict, TooManyTasks
from app.utils.formatting import h
from app.utils.validators import parse_float, parse_int

ALL = frozenset({ChatKind.PRIVATE, ChatKind.BUSINESS, ChatKind.GROUP})
PERSONAL = frozenset({ChatKind.PRIVATE, ChatKind.BUSINESS})


@dataclass(frozen=True)
class SpamArgs:
    text: str | None  # None: `.spam 10` — the replied-to message's text or the default text
    count: int
    interval: float | None


def make_spam_parser(max_count: int, min_interval: float):  # type: ignore[no-untyped-def]
    def parse(parsed: ParsedCommand) -> SpamArgs:
        tokens = parsed.tokens
        if not tokens:
            raise UsageError("usage.missing_args")
        if len(tokens) == 1 and not tokens[0].quoted:
            count = parse_int(tokens[0].value, 1, max_count)
            if count is None:
                raise UsageError("usage.spam_count", max=max_count)
            return SpamArgs(None, count, None)
        if tokens[0].quoted:
            text, rest = tokens[0].value, [t.value for t in tokens[1:]]
        else:
            # Without quotes: `.spam hello there 5` — the last word is the count, the rest is text.
            values = [t.value for t in tokens]
            text, rest = " ".join(values[:-1]), values[-1:]
        if not text.strip() or len(text) > MAX_TEXT_LENGTH:
            raise UsageError("usage.spam_text", max=MAX_TEXT_LENGTH)
        if not rest or len(rest) > 2:
            raise UsageError("usage.missing_args" if not rest else "usage.too_many_args")
        count = parse_int(rest[0], 1, max_count)
        if count is None:
            raise UsageError("usage.spam_count", max=max_count)
        interval = None
        if len(rest) == 2:
            interval = parse_float(rest[1].replace(",", "."), min_interval, 60.0)
            if interval is None:
                raise UsageError("usage.spam_interval", min=min_interval)
        return SpamArgs(text, count, interval)

    return parse


async def spam(ctx: CommandContext, args: SpamArgs) -> None:
    services = ctx.services
    config = services.config
    text = args.text
    if text is None:
        replied = ctx.message.reply_to_message
        text = (replied.text or replied.caption) if replied else None
        text = (text or ctx.t("spam.default_text")).strip()[:MAX_TEXT_LENGTH]
    interval = args.interval if args.interval is not None else float(ctx.prefs.get("spam.interval"))
    if args.count > config.free_spam_max and not await services.pro.is_pro(ctx.user.id):
        raise CommandError("pro.spam_needed", max=config.free_spam_max, price=config.pro_price_stars)
    if args.count > config.spam_free_count:
        if ctx.kind is ChatKind.GROUP:
            raise CommandError("spam.group_max", max=config.spam_free_count)
        if ctx.kind is ChatKind.BUSINESS:
            # Many messages to another person only with their permission for this chat.
            from app.handlers.spam_consent import ask_consent, use_consent

            if not await use_consent(services, ctx.user.id, ctx.chat_id):
                await ask_consent(ctx, text, args.count, interval)
                return
    await start_spam(services, target_of(ctx), text, args.count, interval)


async def start_spam(services, target, text: str, count: int, interval: float) -> None:  # type: ignore[no-untyped-def]
    try:
        await services.spam.start(target, text, count, interval)
    except TaskConflict:
        raise CommandError("spam.already") from None
    except TooManyTasks:
        raise CommandError("spam.too_many_tasks", max=services.config.max_active_tasks_per_user) from None


def parse_unspam(parsed: ParsedCommand) -> bool:
    values = [t.value.lower() for t in parsed.tokens]
    if not values:
        return False
    if values == ["all"]:
        return True
    raise UsageError("usage.too_many_args")


async def unspam(ctx: CommandContext, everywhere: bool) -> None:
    handles = await ctx.services.spam.stop(ctx.user.id, None if everywhere else ctx.chat_id)
    if not handles:
        raise CommandError("spam.none")


async def echo(ctx: CommandContext, _: None) -> None:
    await ctx.services.echo.enable(ctx.user.id, ctx.chat_id)
    await ctx.services.audit.log(ctx.user.id, "echo.enable", chat_id=ctx.chat_id)
    await ctx.reply(ctx.t("echo.enabled", chat=h(ctx.chat_title)))


async def unecho(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.echo.disable(ctx.user.id, ctx.chat_id):
        raise CommandError("echo.already_off")
    await ctx.services.audit.log(ctx.user.id, "echo.disable", chat_id=ctx.chat_id)
    await ctx.reply(ctx.t("echo.disabled", chat=h(ctx.chat_title)))


def make_print_parser(max_minutes: int):  # type: ignore[no-untyped-def]
    def parse(parsed: ParsedCommand) -> int | None:
        if not parsed.tokens:
            return None
        if len(parsed.tokens) > 1:
            raise UsageError("usage.too_many_args")
        minutes = parse_int(parsed.tokens[0].value, 1, max_minutes)
        if minutes is None:
            raise UsageError("usage.minutes", max=max_minutes)
        return minutes

    return parse


async def print_(ctx: CommandContext, minutes: int | None) -> None:
    minutes = minutes or int(ctx.prefs.get("print.minutes"))
    if ctx.kind is ChatKind.PRIVATE:
        from app.handlers.print_menu import print_chooser  # chat picker lives with its callbacks

        await print_chooser(ctx.services, ctx.message.chat.id, ctx.user, ctx.lang, minutes, page=0)
        return
    try:
        _, replaced = await ctx.services.typing.start(target_of(ctx), minutes)
    except TooManyTasks:
        raise CommandError("spam.too_many_tasks", max=ctx.services.config.max_active_tasks_per_user) from None
    key = "print.switched" if replaced else "print.started"
    await ctx.reply(ctx.t(key, chat=h(ctx.chat_title), minutes=minutes))


async def unprint(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.typing.stop(ctx.user.id):
        raise CommandError("print.none")
    await ctx.reply(ctx.t("print.stopped"))


def register(registry: CommandRegistry, max_count: int, min_interval: float, max_minutes: int) -> None:
    registry.add_feature(Feature("spam", Category.AUTOMATION, "🔁", ("spam", "unspam"), order=10))
    registry.add_feature(Feature("echo", Category.AUTOMATION, "📣", ("echo", "unecho"), order=20))
    registry.add_feature(Feature("print", Category.AUTOMATION, "⌨️", ("print", "unprint"), order=30))
    registry.add(
        CommandSpec(
            "spam",
            "spam",
            spam,
            ALL,
            parse=make_spam_parser(max_count, min_interval),
            group_requirements=frozenset({Requirement.GROUP_ADMIN}),
            sends_to_chat=True,
            cooldown=2,
        )
    )
    registry.add(CommandSpec("unspam", "spam", unspam, ALL, parse=parse_unspam, toggleable=False))
    registry.add(CommandSpec("echo", "echo", echo, PERSONAL, parse=no_args, sends_to_chat=True))
    registry.add(CommandSpec("unecho", "echo", unecho, PERSONAL, parse=no_args, toggleable=False))
    registry.add(
        CommandSpec(
            "print",
            "print",
            print_,
            PERSONAL,
            parse=make_print_parser(max_minutes),
            requirements=frozenset({Requirement.BUSINESS_CONNECTION}),
            sends_to_chat=True,
        )
    )
    registry.add(CommandSpec("unprint", "print", unprint, PERSONAL, parse=no_args, toggleable=False))
