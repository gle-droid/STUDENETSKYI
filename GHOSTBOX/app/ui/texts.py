"""Texts generated from the command registry: feature cards and the command list. Their layout: see `app.ui.rich`."""

from __future__ import annotations

from typing import Any

from app.commands.parser import ALIASES
from app.commands.registry import CATEGORY_ORDER, Category, ChatKind, CommandRegistry, Feature
from app.config import Settings
from app.i18n import t
from app.services.settings_service import Prefs
from app.utils.formatting import h


def limit_params(config: Settings) -> dict[str, Any]:
    return {
        "max_count": config.spam_max_count,
        "min_interval": config.spam_min_interval,
        "max_minutes": config.print_max_minutes,
        "daily": min(config.sokrat_daily_replies_per_chat, config.ai_daily_requests_per_user or config.sokrat_daily_replies_per_chat),
        "media_mb": config.download_limit_bytes // (1024 * 1024),
        "archive_mb": config.upload_limit_bytes // (1024 * 1024),
    }


def feature_title(lang: str, feature: Feature) -> str:
    return f"{feature.emoji} {t(lang, f'feat.{feature.key}.title')}"


def feature_enabled(prefs: Prefs, feature: Feature) -> bool:
    return prefs.feature_on(feature.key)


def feature_working(prefs: Prefs, feature: Feature) -> bool:
    """Anti-delete does nothing until the person switches it on; the other functions wait for their commands."""
    return prefs.antidelete_any if feature.key == "antidelete" else feature_enabled(prefs, feature)


def catch_state(lang: str, prefs: Prefs) -> str:
    """Where anti-delete works now."""
    if prefs.antidelete_on:
        return t(lang, "antidelete.state_on")
    if prefs.antidelete_any:
        return t(lang, "antidelete.state_some", count=len(prefs.get("antidelete.chats")))
    return t(lang, "antidelete.state_off")


def catch_done(lang: str, prefs: Prefs, on: bool, chat: str | None) -> str:
    """What a switch of anti-delete has done; `prefs` are the new ones, `chat` is the title when it was about one chat."""
    chosen = len(prefs.get("antidelete.chats"))
    if on:
        return t(lang, "antidelete.on") if chat is None else t(lang, "antidelete.here", chat=h(chat), count=chosen)
    return t(lang, "antidelete.off_here", count=chosen) if prefs.antidelete_any else t(lang, "antidelete.off")


def where_text(lang: str, registry: CommandRegistry, feature: Feature) -> str:
    kinds: set[ChatKind] = set()
    for spec in registry.commands_of(feature.key):
        kinds |= set(spec.contexts)
    return ", ".join(t(lang, f"ctx.{k.value}") for k in ChatKind if k in kinds)


def functions_text(lang: str, registry: CommandRegistry) -> str:
    """Every category with the features it holds."""
    lines = [t(lang, "functions.title"), ""]
    for category in CATEGORY_ORDER:
        name = t(lang, f"cat.{category.value}").split(" ", 1)[1]  # without the emoji
        features = ", ".join(t(lang, f"feat.{feature.key}.title") for feature in registry.features(category))
        lines.append(f"• <b>{name}</b> — {features}")
    return "\n".join(lines)


def category_text(lang: str, registry: CommandRegistry, category: Category) -> str:
    """The main command of every feature and what it does."""
    lines = [t(lang, "category.title"), ""]
    lines += [_command_line(lang, feature.commands[0]) for feature in registry.features(category)]
    return "\n".join(lines)


def feature_card(lang: str, registry: CommandRegistry, feature: Feature, prefs: Prefs) -> str:
    parts = [f"<b>{feature_title(lang, feature)}</b>"]
    if not feature_enabled(prefs, feature):
        parts.append(t(lang, "card.state_off"))
    elif feature.key == "antidelete":
        parts.append(catch_state(lang, prefs))
    parts.append(t(lang, f"feat.{feature.key}.desc"))
    specs = registry.commands_of(feature.key)
    commands = [f"• <code>{h(t(lang, f'cmd.{s.name}.syntax'))}</code> — {h(t(lang, f'cmd.{s.name}.short'))}" for s in specs]
    parts.append("\n".join([f"<b>{t(lang, 'card.commands')}</b>", *commands]))
    example = t(lang, f"cmd.{specs[0].name}.example")
    if example != f".{specs[0].name}":  # the bare command is in the list already
        parts.append(f"{t(lang, 'card.example')}: <code>{h(example)}</code>")
    parts.append(f"<i>{t(lang, 'card.where')}: {where_text(lang, registry, feature)}</i>")
    return "\n\n".join(parts)


def feature_details(lang: str, feature: Feature, config: Settings) -> str:
    params = limit_params(config)
    parts = ("how", "perms", "toggle", "limits")
    return "\n\n".join(f"<b>{t(lang, f'card.{part}')}</b>\n{t(lang, f'feat.{feature.key}.{part}', **params)}" for part in parts)


def _command_line(lang: str, name: str) -> str:
    return f"• <code>.{name}</code> — {h(t(lang, f'cmd.{name}.short'))}"


def command_list(lang: str, registry: CommandRegistry, kind: ChatKind | None = None) -> str:
    """The commands that do something, by category. How to turn them off is said once at the end."""
    parts = [t(lang, "help.title")]
    for category in CATEGORY_ORDER:
        names = [feature.commands[0] for feature in registry.features(category)]
        lines = [_command_line(lang, name) for name in names if kind is None or kind in registry.get(name).contexts]
        if lines:
            parts.append("\n".join([f"<b>{t(lang, f'cat.{category.value}')}</b>", *lines]))
    parts.append(t(lang, "help.footer"))
    return "\n\n".join(parts)


def command_details(lang: str, registry: CommandRegistry, name: str, config: Settings, prefs: Prefs) -> str | None:
    name = name.lstrip(".").lower()
    spec = registry.get(ALIASES.get(name, name))
    if spec is None:
        return None
    feature = registry.feature(spec.feature)
    assert feature is not None
    return feature_card(lang, registry, feature, prefs) + "\n\n" + feature_details(lang, feature, config)
