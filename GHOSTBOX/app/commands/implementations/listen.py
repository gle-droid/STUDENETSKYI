""".text: reply to a voice message or a round video and read it instead of listening."""

from __future__ import annotations

import asyncio

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.ai import typing
from app.commands.implementations.automation import ALL
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.clips import ClipError
from app.services.listen_service import MAX_SECONDS
from app.utils.formatting import h, split_text

TO_CHAT = {"чат", "chat"}
PART = 3500  # characters: a title and the name of the chat stand above them


def parse_text(parsed: ParsedCommand) -> bool:
    """True: the words go to the chat, not only to the owner."""
    if not parsed.tokens:
        return False
    if len(parsed.tokens) > 1 or parsed.tokens[0].value.lower() not in TO_CHAT:
        raise UsageError("usage.listen")
    return True


async def text(ctx: CommandContext, to_chat: bool) -> None:
    replied = ctx.message.reply_to_message
    recorded = replied and (replied.voice or replied.video_note)
    if replied is None or not recorded:
        raise CommandError("text.reply_to_recording")
    if replied.has_protected_content:
        raise CommandError("text.protected")
    if recorded.duration > MAX_SECONDS:
        raise CommandError("text.too_long")
    in_business = ctx.kind is ChatKind.BUSINESS
    if in_business and to_chat and not (ctx.connection and ctx.connection.can("can_reply")):
        raise CommandError("dispatch.need_reply_right")
    # Without "chat" the other person does not see that anything is being done.
    hint = asyncio.create_task(typing(ctx.sender)) if to_chat or not in_business else None
    try:
        heard = await ctx.services.listen.write_down(ctx.user.id, replied)
    except ClipError as exc:
        raise CommandError(f"text.{exc.reason}") from None
    finally:
        if hint is not None:
            hint.cancel()
    if not heard.text:
        raise CommandError("text.no_speech")
    parts = split_text(heard.text, PART)
    if in_business and to_chat:
        for index, part in enumerate(parts):
            await ctx.sender.send_text(f"📝 {part}" if index == 0 else part, reply_to=replied.message_id if index == 0 else None)
        if not heard.whole:
            await ctx.reply(ctx.t("text.not_whole"))
        return
    minutes, seconds = divmod(recorded.duration, 60)
    title = ctx.t("text.voice" if replied.voice else "text.note", length=f"{minutes}:{seconds:02}")
    for index, part in enumerate(parts):
        lines = [title] if index == 0 else []
        lines.append(f"<blockquote expandable>{h(part)}</blockquote>")
        if index == len(parts) - 1 and not heard.whole:
            lines.append(ctx.t("text.not_whole"))
        await ctx.reply("\n".join(lines))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("text", Category.VOICE, "📝", ("text",), order=1))
    registry.add(CommandSpec("text", "text", text, ALL, parse=parse_text, requirements=frozenset({Requirement.AI})))
