""".burn: a message that deletes itself for both sides."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.parser import ParsedCommand, ParseError, tokenize
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.utils.validators import DurationError, parse_duration

BUSINESS = frozenset({ChatKind.BUSINESS})
MIN_BURN = 5
MAX_BURN = 24 * 3600
SECONDS = {"", "s", "sec", "secs", "second", "seconds", "с", "сек", "секунд", "секунда", "секунды", "секунду"}
TIME_RE = re.compile(r"(\d{1,5})(?:[^\S\n]*([a-zа-яё]+))?(?=\s|$)\s*", re.IGNORECASE)


@dataclass(frozen=True)
class BurnArgs:
    seconds: int
    text: str


def seconds_of(amount: str, unit: str) -> int | None:
    """None: there is no such unit of time."""
    if unit.lower() in SECONDS:
        return int(amount)
    try:
        return parse_duration(amount + unit).seconds
    except DurationError:
        return None


def parse_burn(parsed: ParsedCommand) -> BurnArgs:
    """`30 sec text`, `30s text`, `5 мин текст`, `30 text`. The text is kept as it is, with its lines and quotes."""
    match = TIME_RE.match(parsed.raw_args)
    if match is None:
        raise UsageError("usage.burn")
    amount, unit = match.group(1), match.group(2) or ""
    seconds, text = seconds_of(amount, unit), parsed.raw_args[match.end() :]
    if seconds is None and parsed.tokens[0].value == amount:  # "30 text": seconds, and the word belongs to the text
        seconds, text = int(amount), parsed.raw_args[len(amount) :].strip()
    if seconds is None or not MIN_BURN <= seconds <= MAX_BURN or not text:
        raise UsageError("usage.burn")
    try:
        tokens = tokenize(text)
    except ParseError:
        tokens = []
    if len(tokens) == 1 and tokens[0].quoted:
        text = tokens[0].value.strip()
    if not text:
        raise UsageError("usage.burn")
    return BurnArgs(seconds, text)


async def burn(ctx: CommandContext, args: BurnArgs) -> None:
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        raise CommandError("burn.no_rights")
    if not ctx.prefs.get("business.delete_commands"):  # otherwise it is gone already
        await ctx.sender.delete([ctx.message.message_id])  # it holds the same text
    sent = await ctx.sender.send_text(args.text)
    await ctx.services.burn.plan(
        ctx.user.id,
        ctx.chat_id,
        ctx.connection.connection_id,
        sent.message_id,
        args.seconds,
        owner=ctx.user.telegram_id,
        lang=ctx.lang,
        title=ctx.chat_title,
    )


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("burn", Category.MESSAGES, "⏱", ("burn",), order=25))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("burn", "burn", burn, BUSINESS, parse=parse_burn, requirements=needs, sends_to_chat=True))
