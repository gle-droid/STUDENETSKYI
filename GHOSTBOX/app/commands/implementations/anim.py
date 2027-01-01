""".anim: moving pictures made of dots or of emoji."""

from __future__ import annotations

import random
from dataclasses import dataclass

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import PERSONAL
from app.commands.implementations.common import target_of
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, CommandRegistry, CommandSpec, Feature
from app.services.animations import ANIMATIONS
from app.services.task_manager import TaskConflict, TooManyTasks

LIST_WORDS = {"list", "список"}
EMOJI_WORDS = {"эмодзи", "емодзи", "эмоджи", "emoji"}
# emoji: names, the first is shown in the Russian list and the last in the English one
PICTURES = {
    "❤": "сердце любовь love heart",
    "🍩": "пончик donut",
    "🧊": "куб кубик cube",
    "🔥": "огонь костёр костер fire",
    "💻": "матрица хакер hacker matrix",
    "🎆": "салют фейерверк fireworks",
}
NAMES = {name: emoji for emoji, names in PICTURES.items() for name in [emoji, *names.split()]}
assert PICTURES.keys() == ANIMATIONS.keys()


@dataclass(frozen=True)
class AnimArgs:
    emoji: str
    style: str  # dots / emoji


def parse_anim(parsed: ParsedCommand) -> AnimArgs | None:
    """None = show the list."""
    words = [t.value.lower().replace("\ufe0f", "") for t in parsed.tokens]
    style = "emoji" if words and words[-1] in EMOJI_WORDS else "dots"
    name = " ".join(words[:-1] if style == "emoji" else words)
    if not name:
        return AnimArgs(random.choice(list(PICTURES)), style)
    if name in LIST_WORDS:
        return None
    if name not in NAMES:
        raise UsageError("usage.anim")
    return AnimArgs(NAMES[name], style)


async def anim(ctx: CommandContext, args: AnimArgs | None) -> None:
    if args is None:
        place = -1 if ctx.lang == "en" else 0
        items = "\n".join(f"{emoji} <code>.anim {names.split()[place]}</code>" for emoji, names in PICTURES.items())
        await ctx.reply_dm(ctx.t("anim.list", items=items))
        return
    if ctx.is_business and (ctx.connection is None or not ctx.connection.can("can_reply")):
        raise CommandError("dispatch.need_reply_right")
    try:
        await ctx.services.anim.start(target_of(ctx), args.emoji, args.style, ctx.message.message_id if ctx.is_business else None)
        ctx.extra["stays"] = True  # it turns into the picture
    except TaskConflict:
        raise CommandError("anim.already") from None
    except TooManyTasks:
        raise CommandError("spam.too_many_tasks", max=ctx.services.config.max_active_tasks_per_user) from None


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("anim", Category.HUMOR, "🎉", ("anim",), order=32))
    registry.add(CommandSpec("anim", "anim", anim, PERSONAL, parse=parse_anim, cooldown=3.0, turns_into_answer=True))
