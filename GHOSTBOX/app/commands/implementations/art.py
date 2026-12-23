""".art: pictures typed with letters and symbols."""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

from aiogram.types import MessageEntity

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import ALL
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature

LIST_WORDS = {"list", "список"}
DRAWINGS_PATH = Path(__file__).resolve().parents[2] / "data" / "art.txt"
# emoji: names, the first is shown in the Russian list and the last in the English one
PICTURES = {
    "👁": "глаз око eye",
    "💀": "череп skull",
    "🤡": "клоун clown",
    "👻": "призрак ghost",
    "🪦": "могила рип rip",
    "🕷": "паук spider",
    "🌹": "роза rose",
    "❤": "любовь 愛 love",
    "🌳": "дерево tree",
    "⚔": "берсерк berserk",
    "🐍": "змея snake",
    "☠": "смерть коса reaper",
}
NAMES = {name: emoji for emoji, names in PICTURES.items() for name in [emoji, *names.split()]}


@dataclass(frozen=True)
class ArtArgs:
    emoji: str | None = None  # None = show the list


def parse_art(parsed: ParsedCommand) -> ArtArgs:
    values = [t.value for t in parsed.tokens]
    if not values:
        return ArtArgs(random.choice(list(PICTURES)))
    name = " ".join(values).lower().replace("\ufe0f", "")
    if name in LIST_WORDS:
        return ArtArgs()
    if name not in NAMES:
        raise UsageError("usage.art")
    return ArtArgs(NAMES[name])


def _load() -> dict[str, str]:
    """Emoji -> drawing. In the file each one stands under `== <its first name>`."""
    drawings = {}
    for block in DRAWINGS_PATH.read_text(encoding="utf-8").split("== ")[1:]:
        name, text = block.split("\n", 1)
        text = text.rstrip()
        if text.startswith(" "):  # Telegram cuts the spaces a message starts with, and the first line would move to the left
            text = "." + text[1:]
        drawings[NAMES[name]] = text
    return drawings


DRAWINGS = _load()


async def art(ctx: CommandContext, args: ArtArgs) -> None:
    if args.emoji is None:
        place = -1 if ctx.lang == "en" else 0
        items = "\n".join(f"{emoji} <code>.art {names.split()[place]}</code>" for emoji, names in PICTURES.items())
        await ctx.reply_dm(ctx.t("art.list", items=items))
        return
    if ctx.kind is ChatKind.BUSINESS and (ctx.connection is None or not ctx.connection.can("can_reply")):
        raise CommandError("dispatch.need_reply_right")
    text = DRAWINGS[args.emoji]
    await ctx.sender.send_text(text, entities=[MessageEntity(type="pre", offset=0, length=len(text))])  # only ASCII: 1 symbol = 1 unit


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("art", Category.HUMOR, "🎨", ("art",), order=30))
    registry.add(CommandSpec("art", "art", art, ALL, parse=parse_art, cooldown=3.0))
