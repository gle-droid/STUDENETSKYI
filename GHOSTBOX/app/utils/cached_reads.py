"""Values from the database that are asked for with every message: read once and kept in memory."""

from __future__ import annotations

import math
import time
from collections.abc import Awaitable, Callable, Hashable

from app.utils.locks import KeyedLock
from app.utils.recent import RecentDict


class CachedReads[K: Hashable, V]:
    """Answers from memory until `forget` says that the value has changed. `None` ("no such row") is not kept.

    Questions about the same thing that come together are answered by one read: after a restart
    a hundred messages of one chat arrive at once. A value that changes while it is being read is
    not kept, because the read may have seen the old one.
    """

    def __init__(self, read: Callable[[K], Awaitable[V | None]], *, limit: int, seconds: float = math.inf) -> None:
        self._read = read
        self._seconds = seconds
        self._kept: RecentDict[K, tuple[float, V]] = RecentDict(limit)
        self._locks = KeyedLock()
        self._changed: dict[K, bool] = {}  # what is being read right now -> has it changed since the read began?

    def known(self, key: K) -> V | None:
        """The value in memory, if there is one."""
        kept = self._kept.get(key)
        return kept[1] if kept is not None and time.monotonic() - kept[0] < self._seconds else None

    async def get(self, key: K) -> V | None:
        value = self.known(key)
        if value is not None:
            return value
        async with self._locks.of(key):
            value = self.known(key)
            if value is not None:
                return value
            self._changed[key] = False
            try:
                value = await self._read(key)
                if value is not None and not self._changed[key]:
                    self._kept[key] = (time.monotonic(), value)
                return value
            finally:
                del self._changed[key]

    def forget(self, key: K) -> None:
        """Call it after every write of the value."""
        self._kept.pop(key, None)
        if key in self._changed:
            self._changed[key] = True

    def forget_where(self, concerns: Callable[[K, V | None], bool]) -> None:
        """Forget by key and value. The value is None for what is being read right now."""
        for key in [k for k, (_, value) in self._kept.items() if concerns(k, value)]:
            self.forget(key)
        for key in [k for k in self._changed if concerns(k, None)]:
            self.forget(key)
