"""Open questions of the bot ("write the answer", "send the key") in Redis, where they outlive a restart (REDIS_URL)."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

CONNECTION = {"socket_timeout": 2.0, "socket_connect_timeout": 2.0, "retry": Retry(NoBackoff(), 1)}
PAUSE = 15.0  # seconds Redis is left alone after a failure: otherwise every update would wait for the timeout


class DialogStorage(RedisStorage):
    """The state is read for every update, so without Redis nothing would work and messages of connected chats would be lost.

    While Redis does not answer, the questions are kept in memory instead.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._memory = MemoryStorage()
        self._down_until = 0.0

    @classmethod
    def connect(cls, url: str) -> DialogStorage:
        return cls.from_url(url, connection_kwargs=dict(CONNECTION))  # type: ignore[return-value]

    async def _redis_or_memory[T](self, from_redis: Callable[[], Awaitable[T]], from_memory: Callable[[], Awaitable[T]]) -> T:
        if time.monotonic() >= self._down_until:
            try:
                return await from_redis()
            except (RedisError, OSError) as exc:
                if time.monotonic() >= self._down_until:  # once, not for every update that was waiting
                    logger.warning("Redis does not answer, open questions are kept in memory for now: %s", exc)
                self._down_until = time.monotonic() + PAUSE
        return await from_memory()

    async def set_state(self, key: StorageKey, state: str | State | None = None) -> None:
        await self._redis_or_memory(lambda: RedisStorage.set_state(self, key, state), lambda: self._memory.set_state(key, state))

    async def get_state(self, key: StorageKey) -> str | None:
        return await self._redis_or_memory(lambda: RedisStorage.get_state(self, key), lambda: self._memory.get_state(key))

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        await self._redis_or_memory(lambda: RedisStorage.set_data(self, key, data), lambda: self._memory.set_data(key, data))

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        return await self._redis_or_memory(lambda: RedisStorage.get_data(self, key), lambda: self._memory.get_data(key))
