"""`.duel`: a dice duel in a Business chat. The loser's messages are deleted for a minute.

The partner accepts by throwing 🎲 themselves, so nobody is muted without having played.
Telegram picks the numbers. State lives in memory: an invitation lasts five minutes and the
penalty one, so a restart only cancels a running game.
"""

from __future__ import annotations

import asyncio
import logging
import time

from aiogram.types import Message

from app.i18n import t
from app.integrations.telegram import ChatSender

logger = logging.getLogger(__name__)

DICE = "🎲"
INVITE_SECONDS = 300
PENALTY_SECONDS = 60
Key = tuple[int, int]  # (user_id, chat_id)


class DuelService:
    def __init__(self) -> None:
        self.suspense = 4.0  # the dice animation: do not reveal the result before it stops
        self._open: dict[Key, float] = {}
        self._playing: set[Key] = set()
        self._penalty: dict[Key, tuple[bool, float]] = {}  # (the owner lost, until)
        self._tasks: set[asyncio.Task[None]] = set()

    def is_busy(self, user_id: int, chat_id: int) -> bool:
        key = (user_id, chat_id)
        return key in self._playing or self._open.get(key, 0.0) > time.monotonic()

    def open(self, user_id: int, chat_id: int) -> None:
        now = time.monotonic()
        self._open = {k: until for k, until in self._open.items() if until > now}
        self._open[(user_id, chat_id)] = now + INVITE_SECONDS

    def is_silenced(self, user_id: int, chat_id: int, *, owner: bool) -> bool:
        penalty = self._penalty.get((user_id, chat_id))
        if penalty is None:
            return False
        if penalty[1] <= time.monotonic():
            del self._penalty[(user_id, chat_id)]
            return False
        return penalty[0] is owner

    def pardon(self, user_id: int, chat_id: int) -> bool:
        """Lift the partner's penalty (`.unmute`). The owner cannot cancel their own."""
        if not self.is_silenced(user_id, chat_id, owner=False):
            return False
        del self._penalty[(user_id, chat_id)]
        return True

    def accept(self, user_id: int, message: Message, sender: ChatSender, name: str, lang: str) -> bool:
        """The partner threw a dice: play if a duel is open. True if the message was used."""
        key = (user_id, message.chat.id)
        if message.dice is None or message.dice.emoji != DICE or message.forward_origin is not None:
            return False  # a forwarded dice would let them pick a lucky number
        if self._open.get(key, 0.0) <= time.monotonic():
            return False
        del self._open[key]
        self._playing.add(key)
        task = asyncio.create_task(self._play(key, message.dice.value, sender, name, lang))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return True

    async def _play(self, key: Key, partner: int, sender: ChatSender, name: str, lang: str) -> None:
        try:
            thrown = await sender.send_dice(DICE)
            mine = thrown.dice.value if thrown.dice else 0
            await asyncio.sleep(self.suspense)
            score = {"name": name, "partner": partner, "mine": mine}
            if mine == partner:
                await sender.send_text(t(lang, "duel.draw", **score))
                self.open(*key)
                return
            owner_lost = mine < partner
            await sender.send_text(t(lang, "duel.owner_lost" if owner_lost else "duel.partner_lost", **score))
            self._penalty[key] = (owner_lost, time.monotonic() + PENALTY_SECONDS)
        except Exception:
            logger.exception("duel failed")
        finally:
            self._playing.discard(key)

    async def shutdown(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
