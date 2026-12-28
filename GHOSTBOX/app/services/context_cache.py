"""Short in-memory history of recent chat messages.

Used as limited context for AI features (.roast, .sokrat) when message storage is off.
Nothing here is persisted; the cache is bounded and cleared on restart or by the user
("Reset context").
"""

from __future__ import annotations

import time
from collections import OrderedDict, deque
from collections.abc import Iterable
from dataclasses import dataclass, replace

from app.utils.recent import RecentDict

IDS_PER_CHAT = 200
GROUP_OWNER_KEY = 0  # group chats are shared between users


@dataclass(frozen=True)
class CachedMessage:
    message_id: int
    sender_id: int | None
    sender_name: str
    is_owner: bool
    text: str
    ts: float
    by_bot: bool = False  # sent by a bot for the owner


class ContextCache:
    def __init__(self, max_chats: int = 5000, per_chat: int = 50, ttl_seconds: float = 6 * 3600) -> None:
        self.max_chats = max_chats
        self.per_chat = per_chat
        self.ttl = ttl_seconds
        self._data: OrderedDict[tuple[int, int], deque[CachedMessage]] = OrderedDict()
        self._ids: RecentDict[tuple[int, int], deque[int]] = RecentDict(max_chats)

    # Ids of the messages seen in a chat, of any kind. Telegram numbers private messages per account,
    # not per chat, so the ids of one chat cannot be worked out: only those seen in it are known.
    def note_id(self, owner_key: int, chat_id: int, message_id: int) -> None:
        ids = self._ids.get((owner_key, chat_id)) or deque(maxlen=IDS_PER_CHAT)
        if message_id not in ids:
            ids.append(message_id)
        self._ids[(owner_key, chat_id)] = ids

    def ids(self, owner_key: int, chat_id: int) -> list[int]:
        return list(self._ids.get((owner_key, chat_id), ()))

    def forget_ids(self, owner_key: int, chat_id: int, message_ids: Iterable[int]) -> None:
        ids = self._ids.get((owner_key, chat_id))
        for message_id in message_ids if ids else ():
            if message_id in ids:
                ids.remove(message_id)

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
                bucket[index] = replace(item, text=text)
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
        for key in [k for k in self._ids if k[0] == owner_key]:
            del self._ids[key]

    def clear_chat(self, owner_key: int, chat_id: int) -> None:
        self._data.pop((owner_key, chat_id), None)
        self._ids.pop((owner_key, chat_id), None)
