"""Texts generated from the command registry: feature cards and the command list."""

from __future__ import annotations

from typing import Any

from app.commands.parser import ALIASES
from app.commands.registry import ChatKind, CommandRegistry, Feature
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


def where_text(lang: str, registry: CommandRegistry, feature: Feature) -> str:
    kinds: set[ChatKind] = set()
    for spec in registry.commands_of(feature.key):
        kinds |= set(spec.contexts)
    return ", ".join(t(lang, f"ctx.{k.value}") for k in ChatKind if k in kinds)


def feature_card(lang: str, registry: CommandRegistry, feature: Feature, config: Settings, prefs: Prefs, details: bool) -> str:
    key = feature.key
    params = limit_params(config)
    header = f"<b>{h(feature_title(lang, feature))}</b>"
    if details:
        parts = [
            header,
            f"<b>{t(lang, 'card.how')}</b>\n{t(lang, f'feat.{key}.how')}",
            f"<b>{t(lang, 'card.perms')}</b>\n{t(lang, f'feat.{key}.perms')}",
            f"<b>{t(lang, 'card.toggle')}</b>\n{t(lang, f'feat.{key}.toggle')}",
            f"<b>{t(lang, 'card.limits')}</b>\n{t(lang, f'feat.{key}.limits', **params)}",
        ]
        return "\n\n".join(parts)
    commands = "\n".join(
        f"<code>{h(t(lang, f'cmd.{spec.name}.syntax'))}</code> — {h(t(lang, f'cmd.{spec.name}.short'))}"
        for spec in registry.commands_of(key)
    )
    example = h(t(lang, f"cmd.{feature.commands[0]}.example"))
    state = t(lang, "card.state_on" if feature_enabled(prefs, feature) else "card.state_off")
    parts = [
        header,
        t(lang, f"feat.{key}.desc"),
        f"<b>{t(lang, 'card.commands')}</b>\n{commands}",
        f"<b>{t(lang, 'card.example')}:</b> <code>{example}</code>",
        f"<b>{t(lang, 'card.where')}:</b> {where_text(lang, registry, feature)}",
        state,
    ]
    return "\n\n".join(parts)


def command_list(lang: str, registry: CommandRegistry, kind: ChatKind | None = None) -> str:
    lines = [t(lang, "help.title"), ""]
    for spec in registry.commands():
        if kind is not None and kind not in spec.contexts:
            continue
        lines.append(f"<code>{h(t(lang, f'cmd.{spec.name}.syntax'))}</code> — {h(t(lang, f'cmd.{spec.name}.short'))}")
    lines += ["", t(lang, "help.footer")]
    return "\n".join(lines)


def command_details(lang: str, registry: CommandRegistry, name: str, config: Settings, prefs: Prefs) -> str | None:
    name = name.lstrip(".").lower()
    spec = registry.get(ALIASES.get(name, name))
    if spec is None:
        return None
    feature = registry.feature(spec.feature)
    assert feature is not None
    return (
        feature_card(lang, registry, feature, config, prefs, False)
        + "\n\n"
        + feature_card(lang, registry, feature, config, prefs, True).split("\n\n", 1)[1]
    )
