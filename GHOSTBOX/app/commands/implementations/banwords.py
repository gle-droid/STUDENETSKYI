""".ban / .unban: delete the partner's messages that contain the owner's forbidden words."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.banwords import MAX_LENGTH, MAX_WORDS, is_valid, normalize
from app.services.chat_modes import BAN
from app.utils.formatting import h

BUSINESS = frozenset({ChatKind.BUSINESS})
ALL_WORDS = {"all", "все"}


def parse_word(parsed: ParsedCommand) -> str:
    """The whole rest of the line is one word or phrase; empty = show the list."""
    word = normalize(" ".join(token.value for token in parsed.tokens))
    if word and not is_valid(word):
        raise UsageError("usage.ban_word", max=MAX_LENGTH)
    return word


async def _words(ctx: CommandContext) -> tuple[list[str], int]:
    enabled, config = await ctx.services.modes.get(ctx.user.id, ctx.chat_id, BAN)
    return (list(config.get("words", [])), int(config.get("count", 0))) if enabled else ([], 0)


async def _show(ctx: CommandContext) -> None:
    words, count = await _words(ctx)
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
    words, count = await _words(ctx)
    if word in words:
        raise CommandError("ban.exists", word=h(word))
    if len(words) >= MAX_WORDS:
        raise CommandError("ban.full", max=MAX_WORDS)
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, BAN, True, {"words": [*words, word], "count": count})
    await ctx.reply_dm(ctx.t("ban.added", chat=h(ctx.chat_title), word=h(word), total=len(words) + 1))


async def unban(ctx: CommandContext, word: str) -> None:
    words, count = await _words(ctx)
    if not word or not words:
        await _show(ctx)
        return
    if word in words:
        words.remove(word)
        await ctx.services.modes.set(ctx.user.id, ctx.chat_id, BAN, bool(words), {"words": words, "count": count} if words else {})
        await ctx.reply_dm(ctx.t("ban.removed", chat=h(ctx.chat_title), word=h(word), total=len(words)))
    elif word in ALL_WORDS:
        await ctx.services.modes.set(ctx.user.id, ctx.chat_id, BAN, False, {})
        await ctx.reply_dm(ctx.t("ban.cleared", chat=h(ctx.chat_title), count=count))
    else:
        raise CommandError("ban.not_found", word=h(word))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("ban", Category.TOOLS, "🚫", ("ban", "unban"), order=7))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("ban", "ban", ban, BUSINESS, parse=parse_word, requirements=needs))
    registry.add(CommandSpec("unban", "ban", unban, BUSINESS, parse=parse_word, requirements=needs))
