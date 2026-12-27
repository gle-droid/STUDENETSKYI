""".auto / .unauto: the owner's own automatic answers to words."""

from __future__ import annotations

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import PERSONAL
from app.commands.implementations.common import ALL_WORDS
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, CommandRegistry, CommandSpec, Feature, Requirement
from app.services.banwords import is_valid, normalize
from app.services.keyword_service import MAX_ANSWER, MAX_RULES, ListIsFullError, Rule
from app.utils.formatting import h, truncate

MAX_WORDS = 10
AROUND = " \"'«»“”?!."  # what people write around a word; a message is searched without it


def parse_auto(parsed: ParsedCommand) -> Rule | None:
    """`.auto цена, прайс = 1500 грн`; nothing = show the list."""
    text = parsed.raw_args.strip()
    if not text:
        return None
    left, equals, answer = text.partition("=")
    words = tuple(dict.fromkeys(word for part in left.split(",") if (word := normalize(part).strip(AROUND))))
    answer = answer.strip()
    if not equals or not answer or len(answer) > MAX_ANSWER or not 0 < len(words) <= MAX_WORDS or not all(map(is_valid, words)):
        raise UsageError("usage.auto")
    return Rule(words, answer)


def parse_word(parsed: ParsedCommand) -> str:
    return normalize(parsed.raw_args).strip(AROUND)


def _listing(rules: list[Rule]) -> str:
    return "\n".join(f"• <code>{h(truncate(', '.join(rule.words), 45))}</code> → {h(truncate(rule.answer, 50))}" for rule in rules)


async def auto(ctx: CommandContext, rule: Rule | None) -> None:
    if ctx.connection is None or not ctx.connection.can("can_reply"):
        raise CommandError("dispatch.need_reply_right")
    if rule is None:
        _, rules = await ctx.services.keywords.switch(ctx.user.id, True)
        await ctx.reply_dm(ctx.t("auto.list", rules=_listing(rules)) if rules else ctx.t("auto.empty"))
        return
    try:
        rules = await ctx.services.keywords.add(ctx.user.id, rule)
    except ListIsFullError:
        raise CommandError("auto.full", max=MAX_RULES) from None
    await ctx.reply_dm(ctx.t("auto.added", words=h(", ".join(rule.words)), answer=h(rule.answer), total=len(rules)))


async def unauto(ctx: CommandContext, word: str) -> None:
    service = ctx.services.keywords
    if not word:
        was_on, _ = await service.switch(ctx.user.id, False)
        await ctx.reply_dm(ctx.t("auto.paused" if was_on else "auto.already_off"))
    elif word in ALL_WORDS:
        await service.clear(ctx.user.id)
        await ctx.reply_dm(ctx.t("auto.cleared"))
    elif (rule := await service.remove(ctx.user.id, word)) is not None:
        await ctx.reply_dm(ctx.t("auto.removed", words=h(", ".join(rule.words))))
    else:
        raise CommandError("auto.not_found", word=h(truncate(word, 100)))


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("auto", Category.AUTOMATION, "💬", ("auto", "unauto"), order=6))
    needs = frozenset({Requirement.BUSINESS_CONNECTION})
    registry.add(CommandSpec("auto", "auto", auto, PERSONAL, parse=parse_auto, any_text=True, requirements=needs))
    registry.add(CommandSpec("unauto", "auto", unauto, PERSONAL, parse=parse_word, any_text=True, toggleable=False, turns_off=True))
