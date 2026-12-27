""".afk / .unafk: one automatic answer to everybody who writes while the owner is away."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import PERSONAL
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.afk_service import clock
from app.utils.formatting import h

MAX_REASON = 200
UNTIL_RE = re.compile(r"(?:^|[\s,]+)(?:до|until|till)\s+(\d{1,2})(?:[:.](\d{2}))?$", re.IGNORECASE)


@dataclass(frozen=True)
class Away:
    reason: str
    until: tuple[int, int] | None  # hours and minutes


def parse_afk(parsed: ParsedCommand) -> Away:
    """`.afk`, `.afk сплю`, `.afk сплю до 9:00`, `.afk до 9`."""
    text, until = " ".join(parsed.raw_args.split()), None
    if match := UNTIL_RE.search(text):
        until = int(match[1]), int(match[2] or 0)
        if until[0] > 23 or until[1] > 59:
            raise UsageError("usage.afk")
        text = text[: match.start()]
    if len(text) > 1 and text[0] in '"«“' and text[-1] in '"»”':
        text = text[1:-1].strip()
    if len(text) > MAX_REASON:
        raise UsageError("usage.afk")
    return Away(text, until)


def until_time(at: tuple[int, int], tz: str, now: datetime | None = None) -> float:
    """The next moment when the clock of the owner shows this time."""
    local = (now or datetime.now(UTC)).astimezone(ZoneInfo(tz))
    moment = local.replace(hour=at[0], minute=at[1], second=0, microsecond=0)
    return (moment if moment > local else moment + timedelta(days=1)).timestamp()


async def afk(ctx: CommandContext, away: Away) -> None:
    if ctx.connection is None or not ctx.connection.can("can_reply"):
        raise CommandError("dispatch.need_reply_right")
    until = until_time(away.until, ctx.tz) if away.until else None
    service = ctx.services.afk
    await service.start(ctx.user.id, away.reason, until, ctx.message.date.timestamp())
    state = (await ctx.services.settings.prefs(ctx.user.id)).get("afk")
    end = ctx.t("afk.on_until", time=clock(until, ctx.tz)) if until else ctx.t("afk.on_write")
    await ctx.reply_dm(ctx.t("afk.on", answer=h(service.answer(ctx.lang, state, ctx.tz)), end=end))


async def unafk(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.afk.back(ctx.user.id, ctx.user.telegram_id, ctx.lang):
        await ctx.reply_dm(ctx.t("afk.already_off"))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("afk", Category.AUTOMATION, "💤", ("afk", "unafk"), order=5))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("afk", "afk", afk, PERSONAL, parse=parse_afk, any_text=True, requirements=needs))
    registry.add(CommandSpec("unafk", "afk", unafk, PERSONAL, parse=no_args, toggleable=False, turns_off=True))
