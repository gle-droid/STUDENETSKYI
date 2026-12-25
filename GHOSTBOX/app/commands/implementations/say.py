""".say: the ghost says your own voice message in a round video."""

from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message, MessageOriginUser

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import ALL
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature
from app.integrations.telegram import SEND_ERRORS
from app.services.say_service import BY_NAME, MAX_SECONDS, VOICES, SayError, Voice


def parse_say(parsed: ParsedCommand) -> Voice:
    values = [token.value.lower() for token in parsed.tokens]
    if not values:
        return VOICES[0]
    if len(values) > 1 or values[0] not in BY_NAME:
        raise UsageError("usage.say")
    return BY_NAME[values[0]]


def _is_own(message: Message, telegram_id: int) -> bool:
    """Said by this person: not by the other one and not forwarded from somebody else."""
    origin = message.forward_origin
    if origin is not None and not (isinstance(origin, MessageOriginUser) and origin.sender_user.id == telegram_id):
        return False
    return message.from_user is not None and message.from_user.id == telegram_id


async def say(ctx: CommandContext, how: Voice) -> None:
    replied = ctx.message.reply_to_message
    if replied is None or replied.voice is None:
        raise CommandError("say.reply_to_voice")
    if not _is_own(replied, ctx.user.telegram_id):
        raise CommandError("say.only_own")
    if replied.voice.duration > MAX_SECONDS:
        raise CommandError("say.too_long")
    try:
        await ctx.sender.send_action("record_video_note")
    except SEND_ERRORS:
        pass  # only a hint that something is coming
    try:
        await ctx.services.say.say(ctx.user.id, ctx.sender, replied, how)
    except SayError as exc:
        raise CommandError(exc.key) from None
    except TelegramBadRequest as exc:
        if "VOICE_MESSAGES_FORBIDDEN" in str(exc):
            raise CommandError("say.forbidden") from None
        raise
    # The ghost has said it: the voice message itself is not needed any more. In the chat with the bot it stays, to try other voices.
    if ctx.kind is ChatKind.BUSINESS and ctx.connection is not None and ctx.connection.can("can_delete_all_messages"):
        await ctx.sender.delete([replied.message_id])


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("say", Category.HUMOR, "🗣", ("say",), order=5))
    registry.add(CommandSpec("say", "say", say, ALL, parse=parse_say, sends_to_chat=True))
