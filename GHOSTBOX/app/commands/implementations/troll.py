"""Trolling in a Business chat: .rhyme, .roll (a funny character; `.role` works too) and .twin (the AI writes like the owner)."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.role_mode import find_role
from app.services.twin_mode import MIN_SAMPLES
from app.utils.formatting import h

BUSINESS = frozenset({ChatKind.BUSINESS})


async def rhyme(ctx: CommandContext, _: None) -> None:
    await ctx.services.rhyme_mode.enable(ctx.user.id, ctx.chat_id)
    await ctx.reply_dm(ctx.t("rhyme.enabled", chat=h(ctx.chat_title)))


async def unrhyme(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.rhyme_mode.disable(ctx.user.id, ctx.chat_id):
        raise CommandError("rhyme.already_off")
    await ctx.reply_dm(ctx.t("rhyme.disabled", chat=h(ctx.chat_title)))


def parse_role(parsed: ParsedCommand) -> str:
    role = find_role(" ".join(parsed.args))
    if role is None:
        raise UsageError("usage.role")
    return role


async def role(ctx: CommandContext, name: str) -> None:
    await ctx.services.role_mode.put_on(ctx.user.id, ctx.chat_id, name)
    await ctx.reply_dm(ctx.t("role.enabled", chat=h(ctx.chat_title), role=ctx.t(f"role.{name}")))


async def unrole(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.role_mode.disable(ctx.user.id, ctx.chat_id):
        raise CommandError("role.already_off")
    await ctx.reply_dm(ctx.t("role.disabled", chat=h(ctx.chat_title)))


async def twin(ctx: CommandContext, _: None) -> None:
    known = len(await ctx.services.twin_mode.samples(ctx.user.id, ctx.chat_id))
    if known < MIN_SAMPLES:
        raise CommandError("twin.few_messages", count=known, needed=MIN_SAMPLES)
    await ctx.services.twin_mode.enable(ctx.user.id, ctx.chat_id)
    await ctx.reply_dm(ctx.t("twin.enabled", chat=h(ctx.chat_title), count=known))


async def untwin(ctx: CommandContext, _: None) -> None:
    if not await ctx.services.twin_mode.disable(ctx.user.id, ctx.chat_id):
        raise CommandError("twin.already_off")
    await ctx.reply_dm(ctx.t("twin.disabled", chat=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("rhyme", Category.AI, "🎤", ("rhyme", "unrhyme"), order=1))
    registry.add_feature(Feature("role", Category.AI, "🎭", ("roll", "unroll"), order=2))
    registry.add(CommandSpec("rhyme", "rhyme", rhyme, BUSINESS, parse=no_args, sends_to_chat=True))
    registry.add(CommandSpec("unrhyme", "rhyme", unrhyme, BUSINESS, parse=no_args, toggleable=False, turns_off=True))
    needs = frozenset({Requirement.AI})
    registry.add(CommandSpec("roll", "role", role, BUSINESS, parse=parse_role, requirements=needs, sends_to_chat=True))
    registry.add(CommandSpec("unroll", "role", unrole, BUSINESS, parse=no_args, toggleable=False, turns_off=True))
    registry.add_feature(Feature("twin", Category.AI, "🤝", ("twin", "untwin"), order=3))
    registry.add(CommandSpec("twin", "twin", twin, BUSINESS, parse=no_args, requirements=needs, sends_to_chat=True))
    registry.add(CommandSpec("untwin", "twin", untwin, BUSINESS, parse=no_args, toggleable=False, turns_off=True))
