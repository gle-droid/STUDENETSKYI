""".text: a voice message, video note, audio or video turned into text by the AI (reply to it)."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError
from app.commands.implementations.automation import ALL
from app.commands.implementations.common import no_args
from app.commands.registry import Category, CommandRegistry, CommandSpec, Feature, Requirement
from app.utils.audio import AudioError, to_wav
from app.utils.formatting import h, split_text

MAX_SECONDS = 300  # longer recordings are cut: 5 minutes
MAX_BYTES = 20 * 1024 * 1024  # the Bot API download limit


def _media(ctx: CommandContext):  # type: ignore[no-untyped-def]
    replied = ctx.message.reply_to_message
    if replied is None:
        raise CommandError("text.need_reply")
    for kind in ("voice", "video_note", "audio", "video"):
        media = getattr(replied, kind, None)
        if media is not None:
            return media
    raise CommandError("text.not_audio")


async def text(ctx: CommandContext, _: None) -> None:
    media = _media(ctx)
    if (media.file_size or 0) > MAX_BYTES:
        raise CommandError("text.too_big")
    buffer = await ctx.bot.download(media.file_id)
    if buffer is None:
        raise CommandError("text.download_failed")
    try:
        wav = await to_wav(buffer.read(), MAX_SECONDS)
    except AudioError as exc:
        raise CommandError(exc.key) from None
    transcript = await ctx.services.ai.transcribe(ctx.user.id, wav, ctx.lang)
    cut = (getattr(media, "duration", 0) or 0) > MAX_SECONDS
    header = ctx.t("text.header") + (" " + ctx.t("text.cut", minutes=MAX_SECONDS // 60) if cut else "")
    await ctx.services.audit.log(ctx.user.id, "text", chat_id=ctx.chat_id)
    for index, part in enumerate(split_text(h(transcript), 3800)):
        await ctx.reply((header + "\n\n" if index == 0 else "") + part)


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("text", Category.AI, "📝", ("text",), order=40))
    registry.add(CommandSpec("text", "text", text, ALL, parse=no_args, requirements=frozenset({Requirement.AI}), cooldown=5.0))
