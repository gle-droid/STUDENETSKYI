""".ban / .unban: delete the partner's messages that contain the owner's forbidden words."""

from __future__ import annotations

from typing import Any

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.common import ALL_WORDS
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.banwords import MAX_LENGTH, MAX_WORDS, is_valid, normalize
from app.services.chat_modes import BAN, Mode
from app.utils.formatting import h

BUSINESS = frozenset({ChatKind.BUSINESS})


def parse_word(parsed: ParsedCommand) -> str:
    """The whole rest of the line is one word or phrase; empty = show the list."""
    word = normalize(" ".join(token.value for token in parsed.tokens))
    if word and not is_valid(word):
        raise UsageError("usage.ban_word", max=MAX_LENGTH)
    return word


def _words(enabled: bool, config: dict[str, Any]) -> tuple[list[str], int]:
    """The forbidden words of the chat and how many messages they have deleted."""
    return (config.get("words", []), int(config.get("count", 0))) if enabled else ([], 0)


async def _show(ctx: CommandContext) -> None:
    words, count = _words(*await ctx.services.modes.get(ctx.user.id, ctx.chat_id, BAN))
    if not words:
        await ctx.reply_dm(ctx.t("ban.empty", chat=h(ctx.chat_title)))
        return
    listing = "\n".join(f"• <code>{h(word)}</code>" for word in words)
    await ctx.reply_dm(ctx.t("ban.list", chat=h(ctx.chat_title), words=listing, count=count))


async def ban(ctx: CommandContext, word: str) -> None:
    if not word:
        await _show(ctx)
        return
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        raise CommandError("ban.no_rights")

    def with_word(enabled: bool, config: dict[str, Any]) -> Mode:
        words, count = _words(enabled, config)
        if word in words:
            raise CommandError("ban.exists", word=h(word))
        if len(words) >= MAX_WORDS:
            raise CommandError("ban.full", max=MAX_WORDS)
        return True, {"words": [*words, word], "count": count}

    before, _ = _words(*await ctx.services.modes.change(ctx.user.id, ctx.chat_id, BAN, with_word))
    await ctx.reply_dm(ctx.t("ban.added", chat=h(ctx.chat_title), word=h(word), total=len(before) + 1))


async def unban(ctx: CommandContext, word: str) -> None:
    def without_word(enabled: bool, config: dict[str, Any]) -> Mode | None:
        words, count = _words(enabled, config)
        if word in words:
            left = [other for other in words if other != word]
            return bool(left), {"words": left, "count": count} if left else {}
        if words and word in ALL_WORDS:
            return False, {}
        if words and word:
            raise CommandError("ban.not_found", word=h(word))
        return None

    before, count = _words(*await ctx.services.modes.change(ctx.user.id, ctx.chat_id, BAN, without_word))
    if not word or not before:
        await _show(ctx)
    elif word in before:
        await ctx.reply_dm(ctx.t("ban.removed", chat=h(ctx.chat_title), word=h(word), total=len(before) - 1))
    else:
        await ctx.reply_dm(ctx.t("ban.cleared", chat=h(ctx.chat_title), count=count))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("ban", Category.TOOLS, "🚫", ("ban", "unban"), order=7))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("ban", "ban", ban, BUSINESS, parse=parse_word, requirements=needs))
    registry.add(CommandSpec("unban", "ban", unban, BUSINESS, parse=parse_word, requirements=needs, toggleable=False, turns_off=True))
