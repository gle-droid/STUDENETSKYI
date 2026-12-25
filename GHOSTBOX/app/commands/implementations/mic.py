""".mic / .unmic: your own recording with the sound of a terrible microphone, a walkie-talkie, life support or a microwave."""

from __future__ import annotations

import contextlib

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import ALL, PERSONAL
from app.commands.implementations.common import here, no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature
from app.integrations.telegram import SEND_ERRORS
from app.services.chat_modes import MIC, SAY
from app.services.clips import MAX_SECONDS, ClipError, is_own
from app.services.mic_service import BY_WORD, EFFECTS, Effect
from app.utils.formatting import h


def parse_mic(parsed: ParsedCommand) -> Effect:
    if not parsed.tokens:
        return EFFECTS[0]
    if len(parsed.tokens) > 1 or (effect := BY_WORD.get(parsed.tokens[0].value.lower())) is None:
        raise UsageError("usage.mic")
    return effect


async def mic(ctx: CommandContext, effect: Effect) -> None:
    replied = ctx.message.reply_to_message
    can_delete = ctx.connection is not None and ctx.connection.can("can_delete_all_messages")
    if replied is None and ctx.kind is not ChatKind.GROUP:  # from now on every recording of the owner in this chat
        if ctx.kind is ChatKind.BUSINESS and not can_delete:
            raise CommandError("mic.no_rights")
        await ctx.services.modes.set(ctx.user.id, ctx.chat_id, SAY, False)  # both want the voice messages: the last command wins
        await ctx.services.modes.set(ctx.user.id, ctx.chat_id, MIC, True, {"name": effect.name})
        await ctx.reply_dm(ctx.t(here(ctx, "mic.on"), chat=h(ctx.chat_title), effect=ctx.t(f"mic.effect_{effect.name}")))
        return
    recorded = replied and (replied.video_note or replied.voice)
    if replied is None or not recorded:
        raise CommandError("mic.reply_to_recording")
    if not is_own(replied, ctx.user.telegram_id):
        raise CommandError("mic.only_own")
    if recorded.duration > MAX_SECONDS:
        raise CommandError("mic.too_long")
    with contextlib.suppress(*SEND_ERRORS):  # only a hint that something is coming
        await ctx.sender.send_action("record_video_note" if replied.video_note else "record_voice")
    try:
        await ctx.services.mic.change(ctx.user.id, ctx.sender, replied, effect)
    except ClipError as exc:
        raise CommandError(f"mic.{exc.reason}") from None
    if ctx.kind is ChatKind.BUSINESS and can_delete:
        await ctx.sender.delete([replied.message_id])


async def unmic(ctx: CommandContext, _: None) -> None:
    enabled, _config = await ctx.services.modes.change(ctx.user.id, ctx.chat_id, MIC, lambda *_: (False, {}))
    await ctx.reply_dm(ctx.t(here(ctx, "mic.off" if enabled else "mic.already_off"), chat=h(ctx.chat_title)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("mic", Category.HUMOR, "🎙", ("mic", "unmic"), order=6))
    registry.add(CommandSpec("mic", "mic", mic, ALL, parse=parse_mic, sends_to_chat=True))
    registry.add(CommandSpec("unmic", "mic", unmic, PERSONAL, parse=no_args, toggleable=False, turns_off=True))
