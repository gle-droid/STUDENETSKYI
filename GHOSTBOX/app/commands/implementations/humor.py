"""Humor: .bull, .fakechat."""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass

from aiogram.types import InlineKeyboardMarkup

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import ALL
from app.commands.implementations.common import no_args
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, ChatKind, CommandRegistry, CommandSpec, Feature
from app.keyboards.common import PRIMARY, url_btn
from app.services.bull_service import MAX_BATCH, MAX_PHRASE_LENGTH, BullLimitError
from app.utils.formatting import h, truncate

BULL_COOLDOWN = 20.0
BULL = "bull"  # chat mode key: auto-reply in a Business chat
BULL_AUTO_HOURS = 2  # the auto mode switches itself off after this
BULL_AUTO_GAP = 5.0  # seconds between two auto-replies in one chat
_last_bull: dict[tuple[int, int], float] = {}


@dataclass(frozen=True)
class BullArgs:
    action: str  # send / add / list / del
    count: int | None = None
    text: str | None = None


def parse_bull(parsed: ParsedCommand) -> BullArgs:
    tokens = parsed.tokens
    if not tokens:
        return BullArgs("send")
    head = tokens[0].value.lower()
    if head in {"add", "добавить"}:
        text = " ".join(t.value for t in tokens[1:]).strip()
        if not text or len(text) > MAX_PHRASE_LENGTH:
            raise UsageError("usage.missing_args" if not text else "usage.invalid")
        return BullArgs("add", text=text)
    if head in {"list", "список"}:
        return BullArgs("list")
    if head in {"del", "delete", "удалить"}:
        if len(tokens) != 2 or not tokens[1].value.isdigit():
            raise UsageError("usage.bull_index")
        return BullArgs("del", count=int(tokens[1].value))
    if len(tokens) == 1 and head.isdigit() and 1 <= int(head) <= MAX_BATCH:
        return BullArgs("send", count=int(head))
    raise UsageError("usage.bull_count")


async def bull(ctx: CommandContext, args: BullArgs) -> None:
    service = ctx.services.bull
    if args.action == "add":
        try:
            index = await service.add(ctx.user.id, args.text or "")
        except BullLimitError:
            raise CommandError("bull.limit") from None
        except ValueError:
            raise UsageError("usage.invalid") from None
        await ctx.reply(ctx.t("bull.added", index=index))
        return
    if args.action == "list":
        items = await service.custom(ctx.user.id)
        if not items:
            await ctx.reply(ctx.t("bull.list_empty"))
            return
        lines = "\n".join(f"{i}. {h(truncate(text, 120))}" for i, text in enumerate(items, start=1))
        await ctx.reply(ctx.t("bull.list", items=lines))
        return
    if args.action == "del":
        if not await service.delete(ctx.user.id, args.count or 0):
            raise UsageError("usage.bull_index")
        await ctx.reply(ctx.t("bull.deleted", index=args.count))
        return

    if ctx.kind is ChatKind.BUSINESS and (ctx.connection is None or not ctx.connection.can("can_reply")):
        raise CommandError("dispatch.need_reply_right")
    if ctx.kind is ChatKind.BUSINESS:
        # In a private chat .bull is an auto-reply mode: 1–3 phrases after each incoming message.
        pro = await ctx.services.pro.is_pro(ctx.user.id)
        until = None if pro else int(time.time()) + BULL_AUTO_HOURS * 3600
        await ctx.services.modes.set(ctx.user.id, ctx.chat_id, BULL, True, {"until": until})
        await ctx.services.audit.log(ctx.user.id, "bull.auto_on", chat_id=ctx.chat_id)
        key = "bull.auto_on_pro" if pro else "bull.auto_on"
        await ctx.reply_dm(ctx.t(key, chat=h(ctx.chat_title), hours=BULL_AUTO_HOURS))
        return
    key = (ctx.user.id, ctx.chat_id)
    last = _last_bull.get(key)
    if last is not None and time.monotonic() - last < BULL_COOLDOWN:
        raise CommandError("dispatch.cooldown", name="bull", seconds=int(BULL_COOLDOWN - (time.monotonic() - last)) + 1)
    _last_bull[key] = time.monotonic()
    phrases = service.pick(ctx.user.id, ctx.chat_id, ctx.prefs, args.count)
    for index, phrase in enumerate(phrases):
        if index:
            await asyncio.sleep(random.uniform(0.3, 0.5))
        await ctx.sender.send_text(phrase)
    await ctx.services.audit.log(ctx.user.id, "bull", chat_id=ctx.chat_id, count=len(phrases))


async def unbull(ctx: CommandContext, _: None) -> None:
    was = await ctx.services.modes.is_enabled(ctx.user.id, ctx.chat_id, BULL)
    await ctx.services.modes.set(ctx.user.id, ctx.chat_id, BULL, False, {})
    await ctx.reply_dm(ctx.t("bull.auto_off" if was else "bull.auto_not_on", chat=h(ctx.chat_title)))


async def fakechat(ctx: CommandContext, _: None) -> None:
    if ctx.kind is not ChatKind.PRIVATE:
        me = await ctx.bot.me()
        markup = InlineKeyboardMarkup(
            inline_keyboard=[[url_btn(ctx.t("btn.open_bot"), f"https://t.me/{me.username}?start=fakechat", PRIMARY)]]
        )
        await ctx.reply(ctx.t("fakechat.redirect"), reply_markup=markup)
        return
    from app.handlers.fakechat import start_wizard

    state = ctx.extra.get("state")
    if state is None:
        raise CommandError("err.generic")
    await start_wizard(ctx.services, ctx.message.chat.id, ctx.lang, state)


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("bull", Category.HUMOR, "😈", ("bull", "unbull"), order=10))
    registry.add_feature(Feature("fakechat", Category.HUMOR, "🎭", ("fakechat",), order=20))
    registry.add(CommandSpec("bull", "bull", bull, ALL, parse=parse_bull))
    registry.add(CommandSpec("unbull", "bull", unbull, frozenset({ChatKind.BUSINESS}), parse=no_args))
    registry.add(CommandSpec("fakechat", "fakechat", fakechat, ALL, parse=no_args))
