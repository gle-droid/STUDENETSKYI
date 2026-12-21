""".save / .saved / .unsave: «Избранное» — keep a message by replying to it."""

from __future__ import annotations

from dataclasses import dataclass

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature
from app.database.models import SavedItem
from app.services.saved_service import SaveRefused, SaveSource, parse_tag
from app.utils.formatting import fmt_datetime, h, truncate

PERSONAL = frozenset({ChatKind.PRIVATE, ChatKind.BUSINESS})


def parse_save(parsed: ParsedCommand) -> str | None:
    if not parsed.tokens:
        return None
    if len(parsed.tokens) > 1:
        raise UsageError("usage.too_many_args")
    tag = parse_tag(parsed.tokens[0].value)
    if tag is None:
        raise UsageError("usage.save_tag")
    return tag


@dataclass(frozen=True)
class SavedArgs:
    item_id: int | None = None
    query: str | None = None


def parse_saved(parsed: ParsedCommand) -> SavedArgs:
    text = " ".join(t.value for t in parsed.tokens).strip()
    if not text:
        return SavedArgs()
    if text.lstrip("#").isdigit() and not text.startswith("#"):
        return SavedArgs(item_id=int(text))
    return SavedArgs(query=text[:64])


def parse_unsave(parsed: ParsedCommand) -> int:
    if len(parsed.tokens) != 1 or not parsed.tokens[0].value.isdigit():
        raise UsageError("usage.unsave")
    return int(parsed.tokens[0].value)


def header(ctx: CommandContext, item: SavedItem) -> str:
    tag = f" · #{h(item.tag)}" if item.tag else ""
    return ctx.t(
        "save.header",
        id=item.id,
        author=h(item.author or "—"),
        chat=h(item.chat_title or "—"),
        date=fmt_datetime(item.message_date, ctx.tz),
        tag=tag,
    )


async def save(ctx: CommandContext, tag: str | None) -> None:
    replied = ctx.message.reply_to_message
    if replied is None:
        raise CommandError("save.need_reply")
    source = SaveSource(ctx.chat_id, ctx.chat_title)
    try:
        item = await ctx.services.saved.add(ctx.user.id, source, replied, tag)
    except SaveRefused as exc:
        raise CommandError(exc.key) from None
    await ctx.services.audit.log(ctx.user.id, "save.add", chat_id=ctx.chat_id)
    await ctx.services.saved.send(ctx.user.telegram_id, item, ctx.t("save.done") + "\n" + header(ctx, item))


async def saved(ctx: CommandContext, args: SavedArgs) -> None:
    service = ctx.services.saved
    if args.item_id is not None:
        item = await service.get(ctx.user.id, args.item_id)
        if item is None:
            raise CommandError("save.not_found", id=args.item_id)
        await service.send(ctx.user.telegram_id, item, header(ctx, item))
        return
    items = await service.search(ctx.user.id, args.query)
    if not items:
        await ctx.reply_dm(ctx.t("save.empty_query" if args.query else "save.empty"))
        return
    total = await service.count(ctx.user.id)
    lines = []
    for item in items:
        preview = item.text or (ctx.t(f"stalk.mt_{item.media_type}") if item.media_type else "")
        tag = f" #{h(item.tag)}" if item.tag else ""
        short = h(truncate(preview.replace("\n", " "), 70))
        lines.append(f"<b>{item.id}.</b> {short} — <i>{h(truncate(item.author or '—', 24))}</i>{tag}")
    title = ctx.t("save.list_query", query=h(args.query)) if args.query else ctx.t("save.list", total=total)
    await ctx.reply_dm(title + "\n\n" + "\n".join(lines) + "\n\n" + ctx.t("save.list_hint"))


async def unsave(ctx: CommandContext, item_id: int) -> None:
    if not await ctx.services.saved.remove(ctx.user.id, item_id):
        raise CommandError("save.not_found", id=item_id)
    await ctx.reply_dm(ctx.t("save.removed", id=item_id))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("save", Category.MESSAGES, "💾", ("save", "saved", "unsave"), order=25))
    registry.add(CommandSpec("save", "save", save, PERSONAL, parse=parse_save))
    registry.add(CommandSpec("saved", "save", saved, PERSONAL, parse=parse_saved))
    registry.add(CommandSpec("unsave", "save", unsave, PERSONAL, parse=parse_unsave))
