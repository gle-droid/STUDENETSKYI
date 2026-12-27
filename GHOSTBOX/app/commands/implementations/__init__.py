"""All dot-commands. A new feature = a module here with a `register()` call below."""

from __future__ import annotations

from app.commands.implementations import (
    ai,
    antigif,
    antimat,
    art,
    automation,
    banwords,
    burn,
    del_messages,
    geo,
    ghost,
    groups,
    humor,
    letters,
    listen,
    messages,
    mic,
    say,
    sound,
    stalk,
    tools,
    troll,
)
from app.commands.registry import CommandRegistry
from app.config import Settings


def build_registry(config: Settings) -> CommandRegistry:
    registry = CommandRegistry()
    del_messages.register(registry)
    automation.register(registry, config.spam_max_count, config.spam_min_interval, config.print_max_minutes)
    ai.register(registry)
    troll.register(registry)
    humor.register(registry)
    listen.register(registry)
    say.register(registry)
    mic.register(registry)
    sound.register(registry)
    art.register(registry)
    messages.register(registry)
    stalk.register(registry)
    ghost.register(registry)
    burn.register(registry)
    groups.register(registry)
    antimat.register(registry)
    antigif.register(registry)
    banwords.register(registry)
    geo.register(registry)
    letters.register(registry)
    tools.register(registry)
    registry.validate()
    return registry
