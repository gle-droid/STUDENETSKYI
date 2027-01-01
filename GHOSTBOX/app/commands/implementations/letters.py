""".font, .flip, .zalgo, .morze: a text in other letters; .type: one that writes itself.

The text is typed after the command or taken from the message it replies to.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import ALL, PERSONAL
from app.commands.implementations.common import target_of, text_or_replied
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, CommandHandler, CommandRegistry, CommandSpec, Feature
from app.services import text_styles
from app.services.anim_service import MAX_TYPED
from app.services.task_manager import TaskConflict, TooManyTasks
from app.services.text_styles import BY_NAME, MAX_TEXT, STYLES, Style, from_morse, has_latin, to_morse
from app.utils.formatting import h


@dataclass(frozen=True)
class FontArgs:
    style: Style | None = None  # None = show the list
    text: str = ""


def raw_text(parsed: ParsedCommand) -> str:
    return parsed.raw_args


def parse_font(parsed: ParsedCommand) -> FontArgs:
    name, *rest = parsed.raw_args.split(maxsplit=1) or [""]
    if not name or name.lower() in {"list", "список"}:
        return FontArgs()
    if name.lower() not in BY_NAME:
        raise UsageError("usage.font")
    return FontArgs(BY_NAME[name.lower()], rest[0] if rest else "")


def changed(change: Callable[[str], str]) -> CommandHandler:
    async def handler(ctx: CommandContext, typed: str) -> None:
        await ctx.sender.send_text(change(text_or_replied(ctx, typed, MAX_TEXT)))

    return handler


async def font(ctx: CommandContext, args: FontArgs) -> None:
    if args.style is None:
        lines = []
        for style in STYLES:
            name = style.en if ctx.lang == "en" else style.ru
            sample = "Ghostbox" if style.latin_only or ctx.lang == "en" else "Призрак"
            lines.append(f"<code>.font {name}</code>: {h(style.write(sample))}")
        await ctx.reply_dm(ctx.t("font.list", items="\n".join(lines)))
        return
    text = text_or_replied(ctx, args.text, MAX_TEXT)
    if args.style.latin_only and not has_latin(text):
        raise CommandError("font.latin_only")
    await ctx.sender.send_text(args.style.write(text))


async def morze(ctx: CommandContext, typed: str) -> None:
    text = text_or_replied(ctx, typed, 4096)
    if read := from_morse(text):
        russian, latin = read
        await ctx.reply(ctx.t("morze.read", russian=h(russian), latin=h(latin)))
        return
    code = to_morse(text[:MAX_TEXT])
    if len(text) > MAX_TEXT:
        raise UsageError("usage.text", max=MAX_TEXT)
    if not code:
        raise CommandError("morze.nothing")
    await ctx.sender.send_text(code)


async def type_(ctx: CommandContext, typed: str) -> None:
    text = text_or_replied(ctx, typed, MAX_TYPED)
    try:
        await ctx.services.anim.type_text(target_of(ctx), text, ctx.message.message_id if ctx.is_business else None)
        ctx.extra["stays"] = True  # it turns into the text
    except TaskConflict:
        raise CommandError("type.already") from None
    except TooManyTasks:
        raise CommandError("spam.too_many_tasks", max=ctx.services.config.max_active_tasks_per_user) from None


def register(registry: CommandRegistry) -> None:
    commands: list[tuple[str, str, CommandHandler, Callable[[ParsedCommand], object]]] = [
        ("font", "🔤", font, parse_font),
        ("flip", "🙃", changed(text_styles.flip), raw_text),
        ("zalgo", "💀", changed(text_styles.zalgo), raw_text),
        ("morze", "📟", morze, raw_text),
    ]
    # A message of a group may not change that often.
    registry.add_feature(Feature("type", Category.TOOLS, "⌨️", ("type",), order=11 + len(commands)))
    registry.add(
        CommandSpec(
            "type", "type", type_, PERSONAL, parse=raw_text, any_text=True, sends_to_chat=True, cooldown=3.0, turns_into_answer=True
        )
    )
    for order, (name, emoji, handler, parse) in enumerate(commands, 11):
        registry.add_feature(Feature(name, Category.TOOLS, emoji, (name,), order=order))
        registry.add(CommandSpec(name, name, handler, ALL, parse=parse, any_text=True, sends_to_chat=True, cooldown=2.0))
