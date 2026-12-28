""".anim: moving pictures made of symbols."""

from __future__ import annotations

import random

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import PERSONAL
from app.commands.implementations.common import target_of
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, CommandRegistry, CommandSpec, Feature
from app.services.animations import ANIMATIONS
from app.services.task_manager import TaskConflict, TooManyTasks

LIST_WORDS = {"list", "список"}
# emoji: names, the first is shown in the Russian list and the last in the English one
PICTURES = {
    "❤": "сердце любовь love heart",
    "🍩": "пончик donut",
    "🧊": "куб кубик cube",
    "🔥": "огонь костёр костер fire",
    "💻": "матрица хакер hacker matrix",
    "🎆": "салют фейерверк fireworks",
    "🚀": "ракета rocket",
    "🐈": "кот кошка cat",
}
NAMES = {name: emoji for emoji, names in PICTURES.items() for name in [emoji, *names.split()]}
assert PICTURES.keys() == ANIMATIONS.keys()


def parse_anim(parsed: ParsedCommand) -> str | None:
    """None = show the list."""
    name = " ".join(t.value for t in parsed.tokens).lower().replace("\ufe0f", "")
    if not name:
        return random.choice(list(PICTURES))
    if name in LIST_WORDS:
        return None
    if name not in NAMES:
        raise UsageError("usage.anim")
    return NAMES[name]


async def anim(ctx: CommandContext, emoji: str | None) -> None:
    if emoji is None:
        place = -1 if ctx.lang == "en" else 0
        items = "\n".join(f"{emoji} <code>.anim {names.split()[place]}</code>" for emoji, names in PICTURES.items())
        await ctx.reply_dm(ctx.t("anim.list", items=items))
        return
    if ctx.is_business and (ctx.connection is None or not ctx.connection.can("can_reply")):
        raise CommandError("dispatch.need_reply_right")
    try:
        await ctx.services.anim.start(target_of(ctx), emoji)
    except TaskConflict:
        raise CommandError("anim.already") from None
    except TooManyTasks:
        raise CommandError("spam.too_many_tasks", max=ctx.services.config.max_active_tasks_per_user) from None


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("anim", Category.HUMOR, "🎉", ("anim",), order=32))
    registry.add(CommandSpec("anim", "anim", anim, PERSONAL, parse=parse_anim, cooldown=3.0))
