""".del: delete the last N messages in the chat — the owner's and the partner's alike.

Telegram numbers private messages per account, not per chat, and deleteBusinessMessages takes no
chat: a guessed id could delete a message in a conversation with someone else. So only ids that
were seen in this very chat are sent: the recent ones from memory and those in the archive.

Telegram rejects the whole batch if one id in it can't be deleted, so a rejected batch is retried
one id at a time. The ids are noted as our own, so antidelete does not report them.
"""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.database.repositories import MessageRepo

BUSINESS = frozenset({ChatKind.BUSINESS})
MAX_DELETE = 100  # also the most ids Telegram takes at once
ARCHIVE_LOOK = 300  # some of the newest in the archive may be deleted already


def parse_del(parsed: ParsedCommand) -> int:
    """`.del 10` — how many of the latest messages to remove."""
    if len(parsed.tokens) != 1 or not parsed.tokens[0].value.isdigit():
        raise UsageError("usage.del")
    count = int(parsed.tokens[0].value)
    if not 1 <= count <= MAX_DELETE:
        raise UsageError("usage.del")
    return count


async def _last_ids(ctx: CommandContext, count: int) -> list[int]:
    """The newest `count` messages known to be in this chat, before the command."""
    known = set(ctx.services.context_cache.ids(ctx.user.id, ctx.chat_id))
    async with ctx.services.db.session() as session:
        rows = await MessageRepo(session).for_dossier(ctx.user.id, ctx.chat_id, ARCHIVE_LOOK)
    known |= {row.message_id for row in rows if row.deleted_at is None}
    return sorted(i for i in known if i < ctx.message.message_id)[-count:]


async def _remove(ctx: CommandContext, ids: list[int]) -> int:
    """How many Telegram really deleted."""
    if await ctx.sender.delete(ids):
        return len(ids)
    if len(ids) == 1:
        return 0
    return sum([await ctx.sender.delete([message_id]) for message_id in ids])


async def delete_last(ctx: CommandContext, count: int) -> None:
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        raise CommandError("del.no_rights")
    ids = await _last_ids(ctx, count)
    ctx.services.store.note_own_deletions(ctx.user.id, ctx.chat_id, ids)
    deleted = await _remove(ctx, ids) if ids else 0
    await ctx.sender.delete([ctx.message.message_id])  # the command itself, if it is still there
    if not deleted:
        await ctx.reply(ctx.t("del.nothing"))
    elif deleted < count:
        await ctx.reply(ctx.t("del.partial", count=deleted, asked=count))
    else:
        await ctx.reply(ctx.t("del.done", count=deleted))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("del", Category.TOOLS, "🧹", ("del",), order=8))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("del", "del", delete_last, BUSINESS, parse=parse_del, requirements=needs))
