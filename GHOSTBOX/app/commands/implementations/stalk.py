""".stalk / .unstalk: a detailed dossier on the partner from YOUR stored conversation with them.

Only messages of this one chat are used. Telegram does not let bots see whom a person talks
to elsewhere, their online status or read receipts, and GHOSTBOX does not try to.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from app.commands.context import CommandContext
from app.commands.errors import CommandError
from app.commands.implementations.common import no_args
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.database.repositories import MessageRepo
from app.integrations.ai_provider import AIError
from app.services.chat_modes import STALK
from app.services.stalk_service import AI_SYSTEM, MAX_MESSAGES, MIN_PARTNER_MESSAGES, build_dossier
from app.utils.formatting import h, split_text

logger = logging.getLogger(__name__)
BUSINESS = frozenset({ChatKind.BUSINESS})


def partner_identity(ctx: CommandContext) -> dict[str, str]:
    chat = ctx.message.chat
    name = " ".join(p for p in (chat.first_name, chat.last_name) if p)
    return {"name": name, "username": chat.username or ""}


async def stalk(ctx: CommandContext, _: None) -> None:
    async with ctx.services.db.session() as s:
        rows = await MessageRepo(s).for_dossier(ctx.user.id, ctx.chat_id, MAX_MESSAGES)
    dossier = await asyncio.to_thread(build_dossier, rows, ctx.chat_title, ctx.tz, ctx.lang, datetime.now(UTC))
    if dossier is None:
        raise CommandError("stalk.not_enough", min=MIN_PARTNER_MESSAGES)
    await ctx.services.modes.set(
        ctx.user.id, ctx.chat_id, STALK, True, {**partner_identity(ctx), "last": int(rows[0].timestamp.timestamp())}
    )
    await ctx.services.audit.log(ctx.user.id, "stalk.report", chat_id=ctx.chat_id)
    for part in split_text(dossier.report):
        await ctx.reply_dm(part)
    if await ctx.services.ai.is_available(ctx.user.id):
        try:
            portrait = await ctx.services.ai.generate(
                ctx.user.id,
                system=AI_SYSTEM,
                messages=[{"role": "user", "content": dossier.ai_input}],
                max_chars=1800,
                purpose="stalk",
            )
        except AIError as exc:
            logger.info("stalk portrait failed: %s", type(exc).__name__)
            await ctx.reply_dm(ctx.t("stalk.ai_failed", reason=ctx.t(exc.key)))
        else:
            await ctx.reply_dm(ctx.t("stalk.ai_title", name=h(ctx.chat_title)) + "\n" + h(portrait))
    await ctx.reply_dm(ctx.t("stalk.watching", name=h(ctx.chat_title)))


async def unstalk(ctx: CommandContext, _: None) -> None:
    was = await ctx.services.modes.is_enabled(ctx.user.id, ctx.chat_id, STALK)
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, STALK, False, {})
    await ctx.reply_dm(ctx.t("stalk.off" if was else "stalk.not_on", name=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("stalk", Category.MESSAGES, "🕵️", ("stalk", "unstalk"), order=30))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("stalk", "stalk", stalk, BUSINESS, parse=no_args, requirements=needs, cooldown=30.0))
    registry.add(CommandSpec("unstalk", "stalk", unstalk, BUSINESS, parse=no_args, requirements=needs, toggleable=False, turns_off=True))
