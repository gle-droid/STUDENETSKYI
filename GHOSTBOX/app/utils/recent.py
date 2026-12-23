"""A dict for caches and notes like "when was this last done": it cannot grow without end."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Hashable


class RecentDict[K: Hashable, V](OrderedDict[K, V]):
    """Keeps the `limit` keys written last and forgets the others."""

    def __init__(self, limit: int) -> None:
        super().__init__()
        self.limit = limit

    def __setitem__(self, key: K, value: V) -> None:
        super().__setitem__(key, value)
        self.move_to_end(key)
        if len(self) > self.limit:
            self.popitem(last=False)
