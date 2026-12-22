"""All dot-commands. A new feature = a module here with a `register()` call below."""

from __future__ import annotations

from app.commands.implementations import ai, antimat, automation, banwords, games, ghost, groups, humor, messages, sound, stalk, tools
from app.commands.registry import CommandRegistry
from app.config import Settings


def build_registry(config: Settings, sokrat_styles: int) -> CommandRegistry:
    registry = CommandRegistry()
    automation.register(registry, config.spam_max_count, config.spam_min_interval, config.print_max_minutes)
    ai.register(registry, sokrat_styles)
    humor.register(registry)
    sound.register(registry)
    messages.register(registry)
    stalk.register(registry)
    ghost.register(registry)
    groups.register(registry)
    antimat.register(registry)
    banwords.register(registry)
    games.register(registry)
    tools.register(registry)
    registry.validate()
    return registry
