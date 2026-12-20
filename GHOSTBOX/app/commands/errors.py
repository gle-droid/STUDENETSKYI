"""Exceptions raised by command handlers; the dispatcher turns them into user messages."""

from __future__ import annotations

from typing import Any


class CommandError(Exception):
    """An expected failure with a translated, user-facing explanation."""

    def __init__(self, key: str, **params: Any) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


class UsageError(CommandError):
    """Wrong arguments: the dispatcher shows the reason plus syntax and example."""

    def __init__(self, key: str = "usage.invalid", **params: Any) -> None:
        super().__init__(key, **params)
