"""Mini-games. `.duel`: both sides throw a dice, the loser is silenced for a minute."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError
from app.commands.implementations.common import no_args
from app.commands.implementations.groups import MUTE
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement

BUSINESS = frozenset({ChatKind.BUSINESS})


async def duel(ctx: CommandContext, _: None) -> None:
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        raise CommandError("duel.no_rights")
    if await ctx.services.modes.is_enabled(ctx.user.id, ctx.chat_id, MUTE):
        raise CommandError("duel.muted")
    if ctx.services.duel.is_busy(ctx.user.id, ctx.chat_id):
        raise CommandError("duel.busy")
    await ctx.sender.send_text(ctx.t("duel.invite"))
    ctx.services.duel.open(ctx.user.id, ctx.chat_id)


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("duel", Category.GAMES, "⚔️", ("duel",), order=10))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("duel", "duel", duel, BUSINESS, parse=no_args, requirements=needs, sends_to_chat=True))
