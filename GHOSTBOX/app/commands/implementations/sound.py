""".sound: your own meme sounds as voice messages (added from Myinstants links or voice replies)."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import ALL
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature
from app.keyboards.callbacks import SoundCb
from app.keyboards.common import DANGER, btn
from app.services.sound_service import MAX_SOUNDS, SoundError, valid_name
from app.utils.formatting import h
from app.utils.recent import RecentDict

ADD_WORDS = {"add", "добавить"}
DEL_WORDS = {"del", "delete", "удалить"}
LIST_WORDS = {"list", "список"}
CLEAR_WORDS = {"clear", "очистить"}
RANDOM_WORDS = {"random", "рандом", "случайный"}
PLAY_COOLDOWN = 3.0  # seconds between two sounds in one chat
_last_play: RecentDict[tuple[int, int], float] = RecentDict(20_000)


@dataclass(frozen=True)
class SoundArgs:
    action: str  # list / add / del / play / random
    name: str | None = None
    url: str | None = None


def parse_sound(parsed: ParsedCommand) -> SoundArgs:
    values = [t.value for t in parsed.tokens]
    if not values or (len(values) == 1 and values[0].lower() in RANDOM_WORDS):
        return SoundArgs("random")
    head = values[0].lower()
    if head in LIST_WORDS and len(values) == 1:
        return SoundArgs("list")
    if head in CLEAR_WORDS and len(values) == 1:
        return SoundArgs("clear")
    if head in ADD_WORDS:
        rest = values[1:]
        url = rest.pop() if rest and rest[-1].lower().startswith(("http://", "https://")) else None
        if not rest:
            raise UsageError("usage.sound_add")
        name = valid_name(" ".join(rest))
        if name is None:
            raise UsageError("usage.sound_name")
        return SoundArgs("add", name, url)
    if head in DEL_WORDS:
        name = valid_name(" ".join(values[1:]))
        if name is None:
            raise UsageError("usage.sound_name")
        return SoundArgs("del", name)
    name = valid_name(" ".join(values))
    if name is None:
        raise UsageError("usage.sound_name")
    return SoundArgs("play", name)


async def sound(ctx: CommandContext, args: SoundArgs) -> None:
    service = ctx.services.sound
    sounds = service.sounds(ctx.prefs)
    if args.action == "list":
        if not sounds:
            await ctx.reply_dm(ctx.t("sound.empty"))
            return
        names = " · ".join(f"<code>{h(n)}</code>" for n in sounds)
        await ctx.reply_dm(ctx.t("sound.list", count=len(sounds), max=MAX_SOUNDS, names=names))
        return
    if args.action == "clear":
        if not sounds:
            await ctx.reply_dm(ctx.t("sound.empty"))
            return
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    btn(ctx.t("sound.btn_clear", count=len(sounds)), SoundCb(action="clear").pack(), DANGER),
                    btn(ctx.t("sound.btn_cancel"), SoundCb(action="cancel").pack()),
                ]
            ]
        )
        await ctx.reply_dm(ctx.t("sound.clear_confirm", count=len(sounds)), reply_markup=markup)
        return
    if args.action == "del":
        if not await service.delete(ctx.user.id, args.name or ""):
            raise CommandError("sound.not_found", name=h(args.name or ""))
        await ctx.reply_dm(ctx.t("sound.deleted", name=h(args.name or "")))
        return
    if args.action == "add":
        name = args.name or ""
        caption = ctx.t("sound.added", name=h(name))
        try:
            if args.url:
                await service.add_from_link(ctx.user.id, ctx.user.telegram_id, name, args.url, caption)
            elif ctx.message.reply_to_message is not None:
                await service.add_from_message(ctx.user.id, ctx.user.telegram_id, name, ctx.message.reply_to_message, caption)
                if ctx.message.reply_to_message.voice is not None:
                    await ctx.reply_dm(caption)
            else:
                raise CommandError("sound.add_how")
        except SoundError as exc:
            raise CommandError(exc.key, **exc.params) from None
        await ctx.services.audit.log(ctx.user.id, "sound.add")
        return

    if not sounds:
        raise CommandError("sound.empty")
    if args.action == "random":
        name = random.choice(list(sounds))
    else:
        name = args.name or ""
        if name not in sounds:
            raise CommandError("sound.not_found", name=h(name))
    if ctx.kind is ChatKind.BUSINESS and (ctx.connection is None or not ctx.connection.can("can_reply")):
        raise CommandError("dispatch.need_reply_right")
    key = (ctx.user.id, ctx.chat_id)
    last = _last_play.get(key)
    if last is not None and time.monotonic() - last < PLAY_COOLDOWN:
        raise CommandError("dispatch.cooldown", name="sound", seconds=int(PLAY_COOLDOWN - (time.monotonic() - last)) + 1)
    _last_play[key] = time.monotonic()
    try:
        await ctx.sender.send_media("voice", sounds[name])
    except TelegramBadRequest as exc:
        if "VOICE_MESSAGES_FORBIDDEN" in str(exc):
            raise CommandError("sound.voice_forbidden") from None
        raise CommandError("sound.send_failed") from None


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("sound", Category.HUMOR, "🔊", ("sound",), order=20))
    registry.add(CommandSpec("sound", "sound", sound, ALL, parse=parse_sound))
