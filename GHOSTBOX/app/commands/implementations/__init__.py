"""All dot-commands. A new feature = a module here with a `register()` call below."""

from __future__ import annotations

from app.commands.implementations import ai, automation, ghost, groups, humor, messages, sound, stalk, tools, transcribe
from app.commands.registry import CommandRegistry
from app.config import Settings


def build_registry(config: Settings, sokrat_styles: int) -> CommandRegistry:
    registry = CommandRegistry()
    automation.register(registry, config.spam_max_count, config.spam_min_interval, config.print_max_minutes)
    ai.register(registry, sokrat_styles)
    transcribe.register(registry)
    humor.register(registry)
    sound.register(registry)
    messages.register(registry)
    stalk.register(registry)
    ghost.register(registry)
    groups.register(registry)
    tools.register(registry)
    registry.validate()
    return registry
