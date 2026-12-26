""".del: delete the last N messages in the chat — the owner's and the partner's alike.

In a private chat message ids run one after another, so the last N are the N ids before the
command. They go through the official deleteBusinessMessages; ids that no longer exist are
ignored by Telegram. The ids are noted as our own, so antidelete does not report them as the
partner deleting their messages.
"""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement

BUSINESS = frozenset({ChatKind.BUSINESS})
MAX_DELETE = 100


def parse_del(parsed: ParsedCommand) -> int:
    """`.del 10` — how many of the latest messages to remove."""
    if len(parsed.tokens) != 1 or not parsed.tokens[0].value.isdigit():
        raise UsageError("usage.del")
    count = int(parsed.tokens[0].value)
    if not 1 <= count <= MAX_DELETE:
        raise UsageError("usage.del")
    return count


async def delete_last(ctx: CommandContext, count: int) -> None:
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        raise CommandError("del.no_rights")
    last = ctx.message.message_id
    ids = list(range(max(1, last - count), last + 1))  # the N before the command, and the command itself
    ctx.services.store.note_own_deletions(ctx.user.id, ctx.chat_id, ids)
    for start in range(0, len(ids), 100):
        await ctx.sender.delete(ids[start : start + 100])
    await ctx.reply(ctx.t("del.done", count=count))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("del", Category.TOOLS, "🧹", ("del",), order=8))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("del", "del", delete_last, BUSINESS, parse=parse_del, requirements=needs))
