"""Command and feature registry.

A *feature* is what the menu shows as a card (e.g. "Spam" with .spam and .unspam).
A *command* is a dot-command with its handler, argument parser, allowed contexts and
requirements. Menus, .help and the dispatcher are all generated from this registry, so a
new feature only needs a module in `commands/implementations/` that registers itself.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.commands.context import CommandContext
    from app.commands.parser import ParsedCommand


class ChatKind(StrEnum):
    PRIVATE = "private"  # the user's DM with GHOSTBOX
    BUSINESS = "business"  # a private chat of the connected Telegram Business account
    GROUP = "group"  # a group/supergroup where GHOSTBOX is a member


class Category(StrEnum):
    AI = "ai"
    VOICE = "voice"
    HUMOR = "humor"
    FONTS = "fonts"
    MESSAGES = "messages"
    SECRET = "secret"
    TOOLS = "tools"
    HELP = "help"
    AUTOMATION = "automation"


CATEGORY_ORDER = list(Category)  # the first one and the longest word are alone in their rows of buttons


class Requirement(StrEnum):
    BUSINESS_CONNECTION = "business_connection"  # an active Business connection is needed
    AI = "ai"  # an AI provider must be available for the user
    GROUP_ADMIN = "group_admin"  # caller must be a group administrator
    GROUP_RESTRICT = "group_restrict"  # caller and bot need the "restrict members" right


ArgParser = Callable[["ParsedCommand"], Any]
CommandHandler = Callable[["CommandContext", Any], Awaitable[None]]


@dataclass(frozen=True)
class Feature:
    key: str
    category: Category
    emoji: str
    commands: tuple[str, ...]
    order: int = 100


@dataclass(frozen=True)
class CommandSpec:
    name: str
    feature: str
    handler: CommandHandler
    contexts: frozenset[ChatKind]
    parse: ArgParser | None = None
    any_text: bool = False  # what follows is just a text: a quote without a pair is not a mistake
    requirements: frozenset[Requirement] = frozenset()
    group_requirements: frozenset[Requirement] = frozenset()
    sends_to_chat: bool = False  # in business chats needs the can_reply right
    cooldown: float = 0.0  # seconds between uses per (user, chat)
    toggleable: bool = True  # can be switched off in settings
    turns_off: bool = False  # only stops something: always allowed (without Pro, in a forbidden chat, with the feature off)
    hidden: bool = False
    turns_into_answer: bool = False  # the command itself is edited, so it is not deleted before it runs (`ctx.extra["stays"]`)

    def requirements_for(self, kind: ChatKind) -> frozenset[Requirement]:
        if kind is ChatKind.GROUP:
            return self.requirements | self.group_requirements
        return self.requirements


@dataclass
class CommandRegistry:
    _features: dict[str, Feature] = field(default_factory=dict)
    _commands: dict[str, CommandSpec] = field(default_factory=dict)

    def add_feature(self, feature: Feature) -> None:
        if feature.key in self._features:
            raise ValueError(f"feature '{feature.key}' already registered")
        self._features[feature.key] = feature

    def add(self, spec: CommandSpec) -> None:
        if spec.name in self._commands:
            raise ValueError(f"command '.{spec.name}' already registered")
        if spec.feature not in self._features:
            raise ValueError(f"command '.{spec.name}' references unknown feature '{spec.feature}'")
        if spec.name not in self._features[spec.feature].commands:
            raise ValueError(f"command '.{spec.name}' is not listed in feature '{spec.feature}'")
        self._commands[spec.name] = spec

    def get(self, name: str) -> CommandSpec | None:
        return self._commands.get(name.lower())

    def feature(self, key: str) -> Feature | None:
        return self._features.get(key)

    def features(self, category: Category | None = None) -> list[Feature]:
        items = [f for f in self._features.values() if category is None or f.category is category]
        return sorted(items, key=lambda f: (f.order, f.key))

    def commands(self, include_hidden: bool = False) -> list[CommandSpec]:
        feature_order = {f.key: (CATEGORY_ORDER.index(f.category), f.order) for f in self._features.values()}
        items = [c for c in self._commands.values() if include_hidden or not c.hidden]
        return sorted(
            items,
            key=lambda c: (
                feature_order[c.feature],
                self._features[c.feature].commands.index(c.name),
            ),
        )

    def commands_of(self, feature_key: str) -> list[CommandSpec]:
        feature = self._features[feature_key]
        return [self._commands[name] for name in feature.commands if name in self._commands]

    def validate(self) -> None:
        """Every command listed by a feature must be registered."""
        for feature in self._features.values():
            for name in feature.commands:
                if name not in self._commands:
                    raise ValueError(f"feature '{feature.key}' lists unregistered command '.{name}'")
