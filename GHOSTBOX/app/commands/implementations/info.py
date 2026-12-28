""".info: who the owner is talking to, sent to the owner's DM.

Only what the person shows to everybody in their profile and the owner's own chat with them.
"""

from __future__ import annotations

import logging

from aiogram.types import Birthdate, Chat, ChatFullInfo

from app.commands.context import CommandContext
from app.commands.implementations.common import no_args
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.database.repositories import MessageRepo
from app.i18n import number
from app.integrations.telegram import SEND_ERRORS, call_with_retry
from app.utils.formatting import display_name, h, to_local

logger = logging.getLogger(__name__)


def _birthday(date: Birthdate) -> str:
    return f"{date.day:02}.{date.month:02}" + (f".{date.year}" if date.year else "")


async def info(ctx: CommandContext, _: None) -> None:
    profile: Chat | ChatFullInfo = ctx.message.chat
    hidden = False
    try:
        profile = await call_with_retry(lambda: ctx.bot.get_chat(ctx.chat_id), max_flood_wait=5)
    except SEND_ERRORS as exc:
        logger.info("the profile is not available: %s", exc)
        hidden = True
    async with ctx.services.db.session() as s:
        total, own, first = await MessageRepo(s).chat_totals(ctx.user.id, ctx.chat_id)

    lines = [ctx.t("info.title", name=h(display_name(profile.first_name, profile.last_name, profile.username)))]
    names = getattr(profile, "active_usernames", None) or ([profile.username] if profile.username else [])
    if names:
        lines.append(ctx.t("info.username", value=", ".join(f"@{h(name)}" for name in names)))
    lines.append(ctx.t("info.id", value=ctx.chat_id))
    if isinstance(profile, ChatFullInfo):
        if profile.birthdate:
            lines.append(ctx.t("info.birthday", value=_birthday(profile.birthdate)))
        if channel := profile.personal_chat:
            lines.append(ctx.t("info.channel", value=h(channel.title or "") + (f" @{h(channel.username)}" if channel.username else "")))
        if profile.bio:
            lines.append(ctx.t("info.bio", value=h(profile.bio)))
    if hidden:
        lines.append(ctx.t("info.hidden"))
    lines.append("")
    if first is not None:
        numbers = {"total": total, "own": own, "partner": total - own}
        lines.append(ctx.t("info.messages", **{key: number(ctx.lang, value) for key, value in numbers.items()}))
        lines.append(ctx.t("info.since", date=to_local(first, ctx.tz).strftime("%d.%m.%Y")))
    if not ctx.prefs.keeps_messages:
        lines.append(ctx.t("info.not_saved"))
    await ctx.reply_dm("\n".join(lines).strip())


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("info", Category.SECRET, "🪪", ("info",), order=32))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("info", "info", info, frozenset({ChatKind.BUSINESS}), parse=no_args, requirements=needs, cooldown=3.0))
