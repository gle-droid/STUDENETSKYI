"""Locks by key: things of one user (or chat) run one after another, everybody else's at the same time."""

from __future__ import annotations

import asyncio
from collections.abc import Hashable
from weakref import WeakValueDictionary


class KeyedLock:
    """A lock per key: `async with locks.of(user_id): ...`. A lock nobody uses is forgotten by itself.

    `slots` is how many may be inside at once (one by default).
    """

    def __init__(self, slots: int = 1) -> None:
        self._slots = slots
        self._locks: WeakValueDictionary[Hashable, asyncio.Semaphore] = WeakValueDictionary()

    def __len__(self) -> int:
        return len(self._locks)

    def of(self, key: Hashable) -> asyncio.Semaphore:
        lock = self._locks.get(key)
        if lock is None:
            lock = self._locks[key] = asyncio.Semaphore(self._slots)
        return lock

    def busy(self, key: Hashable) -> bool:
        lock = self._locks.get(key)
        return lock is not None and lock.locked()
