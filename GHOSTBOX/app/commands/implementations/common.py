"""Helpers shared by command implementations."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import UsageError
from app.commands.parser import ParsedCommand
from app.services.notify import TaskTarget

ALL_WORDS = {"all", "все", "всё"}  # `.unspam all`, `.antimat all`, `.unban all`


def no_args(parsed: ParsedCommand) -> None:
    if parsed.tokens:
        raise UsageError("usage.too_many_args")


def target_of(ctx: CommandContext) -> TaskTarget:
    """Where a background task started by this command runs and reports."""
    return TaskTarget(
        user_id=ctx.user.id,
        owner_telegram_id=ctx.user.telegram_id,
        chat_id=ctx.chat_id,
        chat_title=ctx.chat_title,
        kind=ctx.kind.value,
        business_connection_id=ctx.connection.connection_id if ctx.is_business and ctx.connection else None,
        lang=ctx.lang,
    )
