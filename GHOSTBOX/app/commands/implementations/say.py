""".say: the ghost says your own voice message, in a voice of its own, in a round video."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import ALL, PERSONAL
from app.commands.implementations.common import here, no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature
from app.integrations.telegram import SEND_ERRORS
from app.services.chat_modes import MIC, SAY
from app.services.clips import MAX_SECONDS, ClipError, is_own
from app.services.say_service import BY_NAME, VOICES, Order, Voice
from app.utils.formatting import h

SOUND_WORDS = {"гс", "голосовое", "voice"}
VIDEO_WORDS = {"кружок", "circle"}


def parse_say(parsed: ParsedCommand) -> Order:
    """A voice and what must come, in any order, each at most once: `.say демон гс`."""
    voices: list[Voice] = []
    kinds: list[bool] = []
    for value in (token.value.lower() for token in parsed.tokens):
        if value in BY_NAME:
            voices.append(BY_NAME[value])
        elif value in SOUND_WORDS | VIDEO_WORDS:
            kinds.append(value in SOUND_WORDS)
        else:
            raise UsageError("usage.say")
    if len(voices) > 1 or len(kinds) > 1:
        raise UsageError("usage.say")
    return Order(voices[0] if voices else VOICES[0], bool(kinds and kinds[0]))


async def _switch_on(ctx: CommandContext, order: Order) -> None:
    """From now on every voice message of the owner in this chat turns into a round video or a voice message of the ghost."""
    if ctx.kind is ChatKind.BUSINESS and (ctx.connection is None or not ctx.connection.can("can_delete_all_messages")):
        raise CommandError("say.no_rights")  # the voice messages would stay next to the videos
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, MIC, False)  # both want the voice messages: the last command wins
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, SAY, True, order.to_save())
    await ctx.reply_dm(
        ctx.t(
            here(ctx, "say.on"),
            chat=h(ctx.chat_title),
            kind=ctx.t("say.as_sound" if order.sound_only else "say.as_video"),
            voice=ctx.t(f"say.voice_{order.voice.look}"),
        )
    )


async def unsay(ctx: CommandContext, _: None) -> None:
    enabled, _config = await ctx.services.modes.change(ctx.user.id, ctx.chat_id, SAY, lambda *_: (False, {}))
    await ctx.reply_dm(ctx.t(here(ctx, "say.off" if enabled else "say.already_off"), chat=h(ctx.chat_title)))


async def say(ctx: CommandContext, order: Order) -> None:
    replied = ctx.message.reply_to_message
    if replied is None and ctx.kind is not ChatKind.GROUP:
        await _switch_on(ctx, order)
        return
    if replied is None or replied.voice is None:
        raise CommandError("say.reply_to_voice")
    if not is_own(replied, ctx.user.telegram_id):
        raise CommandError("say.only_own")
    if replied.voice.duration > MAX_SECONDS:
        raise CommandError("say.too_long")
    try:
        await ctx.sender.send_action("record_voice" if order.sound_only else "record_video_note")
    except SEND_ERRORS:
        pass  # only a hint that something is coming
    try:
        await ctx.services.say.say(ctx.user.id, ctx.sender, replied, order)
    except ClipError as exc:
        raise CommandError(f"say.{exc.reason}") from None
    # The ghost has said it: the voice message itself is not needed any more. In the chat with the bot it stays, to try other voices.
    if ctx.kind is ChatKind.BUSINESS and ctx.connection is not None and ctx.connection.can("can_delete_all_messages"):
        await ctx.sender.delete([replied.message_id])


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("say", Category.HUMOR, "🗣", ("say", "unsay"), order=5))
    registry.add(CommandSpec("say", "say", say, ALL, parse=parse_say, sends_to_chat=True))
    registry.add(CommandSpec("unsay", "say", unsay, PERSONAL, parse=no_args, toggleable=False, turns_off=True))
