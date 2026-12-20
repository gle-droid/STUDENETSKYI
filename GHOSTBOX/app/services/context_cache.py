"""Short in-memory history of recent chat messages.

Used as limited context for AI features (.roast, .sokrat) when message storage is off.
Nothing here is persisted; the cache is bounded and cleared on restart or by the user
("Reset context").
"""

from __future__ import annotations

import time
from collections import OrderedDict, deque
from dataclasses import dataclass

GROUP_OWNER_KEY = 0  # group chats are shared between users


@dataclass(frozen=True)
class CachedMessage:
    message_id: int
    sender_id: int | None
    sender_name: str
    is_owner: bool
    text: str
    ts: float


class ContextCache:
    def __init__(self, max_chats: int = 5000, per_chat: int = 50, ttl_seconds: float = 6 * 3600) -> None:
        self.max_chats = max_chats
        self.per_chat = per_chat
        self.ttl = ttl_seconds
        self._data: OrderedDict[tuple[int, int], deque[CachedMessage]] = OrderedDict()

    def add(self, owner_key: int, chat_id: int, message: CachedMessage) -> None:
        if not message.text:
            return
        key = (owner_key, chat_id)
        bucket = self._data.get(key)
        if bucket is None:
            bucket = deque(maxlen=self.per_chat)
            self._data[key] = bucket
        self._data.move_to_end(key)
        if any(m.message_id == message.message_id for m in bucket):
            return
        bucket.append(message)
        while len(self._data) > self.max_chats:
            self._data.popitem(last=False)

    def update_text(self, owner_key: int, chat_id: int, message_id: int, text: str) -> None:
        bucket = self._data.get((owner_key, chat_id))
        if not bucket:
            return
        for index, item in enumerate(bucket):
            if item.message_id == message_id:
                bucket[index] = CachedMessage(
                    item.message_id, item.sender_id, item.sender_name, item.is_owner, text, item.ts
                )
                return

    def recent(self, owner_key: int, chat_id: int, limit: int = 30) -> list[CachedMessage]:
        bucket = self._data.get((owner_key, chat_id))
        if not bucket:
            return []
        cutoff = time.time() - self.ttl
        items = [m for m in bucket if m.ts >= cutoff]
        return items[-limit:]

    def clear_owner(self, owner_key: int) -> None:
        for key in [k for k in self._data if k[0] == owner_key]:
            del self._data[key]

    def clear_chat(self, owner_key: int, chat_id: int) -> None:
        self._data.pop((owner_key, chat_id), None)
