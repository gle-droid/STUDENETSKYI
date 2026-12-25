""".say: the ghost says your own voice message, in a voice of its own, in a round video."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import ALL
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature
from app.integrations.telegram import SEND_ERRORS
from app.services.chat_modes import SAY
from app.services.say_service import BY_NAME, MAX_SECONDS, VOICES, SayError, Voice, is_own
from app.utils.formatting import h


def parse_say(parsed: ParsedCommand) -> Voice:
    values = [token.value.lower() for token in parsed.tokens]
    if not values:
        return VOICES[0]
    if len(values) > 1 or values[0] not in BY_NAME:
        raise UsageError("usage.say")
    return BY_NAME[values[0]]


async def _switch_on(ctx: CommandContext, how: Voice) -> None:
    """From now on every voice message of the owner in this chat turns into a round video."""
    if ctx.connection is None or not ctx.connection.can("can_delete_all_messages"):
        raise CommandError("say.no_rights")  # the voice messages would stay next to the videos
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, SAY, True, {"voice": how.look})
    await ctx.reply_dm(ctx.t("say.on", chat=h(ctx.chat_title), voice=ctx.t(f"say.voice_{how.look}")))


async def unsay(ctx: CommandContext, _: None) -> None:
    enabled, _config = await ctx.services.modes.change(ctx.user.id, ctx.chat_id, SAY, lambda *_: (False, {}))
    await ctx.reply_dm(ctx.t("say.off" if enabled else "say.already_off", chat=h(ctx.chat_title)))


async def say(ctx: CommandContext, how: Voice) -> None:
    replied = ctx.message.reply_to_message
    if replied is None and ctx.kind is ChatKind.BUSINESS:
        await _switch_on(ctx, how)
        return
    if replied is None or replied.voice is None:
        raise CommandError("say.reply_to_voice")
    if not is_own(replied, ctx.user.telegram_id):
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
    # The ghost has said it: the voice message itself is not needed any more. In the chat with the bot it stays, to try other voices.
    if ctx.kind is ChatKind.BUSINESS and ctx.connection is not None and ctx.connection.can("can_delete_all_messages"):
        await ctx.sender.delete([replied.message_id])


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("say", Category.HUMOR, "🗣", ("say", "unsay"), order=5))
    registry.add(CommandSpec("say", "say", say, ALL, parse=parse_say, sends_to_chat=True))
    business = frozenset({ChatKind.BUSINESS})
    registry.add(CommandSpec("unsay", "say", unsay, business, parse=no_args, toggleable=False, turns_off=True))
