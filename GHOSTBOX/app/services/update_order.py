"""Keeps updates about one message in the order Telegram sent them.

aiogram handles every update in a task of its own, so "this message was deleted" can overtake
"here is a new message" while that one is still being saved — and the deleted text would be
lost, although the bot did receive it. A handler joins the queue of its message before its
first `await` (so the places in the queue follow the order of the updates) and leaves it as
soon as the message is saved. Different messages never wait for each other.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Iterable

Key = tuple[str, int, int]  # business connection, chat, message

WAIT_LIMIT = 15.0  # seconds: a stuck handler must not hold the updates after it for ever


class Turn:
    """A place in the queue of one message."""

    def __init__(self, order: MessageOrder, key: Key, previous: Turn | None) -> None:
        self._order = order
        self._key = key
        self._previous = previous
        self.finished = asyncio.Event()

    async def wait(self) -> None:
        """Wait until everything that came earlier about this message is done."""
        previous, self._previous = self._previous, None
        if previous is not None:
            await _wait_all([previous])

    def done(self) -> None:
        """Let the next update about this message in. May be called more than once."""
        self.finished.set()
        self._order.forget(self._key, self)

    def __enter__(self) -> Turn:
        return self

    def __exit__(self, *_: object) -> None:
        self.done()


class MessageOrder:
    def __init__(self) -> None:
        self._last: dict[Key, Turn] = {}

    def __len__(self) -> int:
        return len(self._last)

    def join(self, connection_id: str, chat_id: int, message_id: int) -> Turn:
        key = (connection_id, chat_id, message_id)
        turn = self._last[key] = Turn(self, key, self._last.get(key))
        return turn

    def forget(self, key: Key, turn: Turn) -> None:
        if self._last.get(key) is turn:
            del self._last[key]

    async def settled(self, connection_id: str, chat_id: int, message_ids: Iterable[int]) -> None:
        """Wait until the updates that came earlier about these messages are done."""
        await _wait_all([turn for i in message_ids if (turn := self._last.get((connection_id, chat_id, i))) is not None])


async def _wait_all(turns: list[Turn]) -> None:
    waiting = [turn.finished.wait() for turn in turns if not turn.finished.is_set()]
    if waiting:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(asyncio.gather(*waiting), WAIT_LIMIT)
