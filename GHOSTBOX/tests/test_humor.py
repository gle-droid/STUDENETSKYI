"""Humor: .bull sends phrases."""

from __future__ import annotations

import asyncio

from app.services.bull_service import MAX_CUSTOM, BullLimitError
from tests.conftest import OWNER_ID, App


async def test_bull_sends_phrases(app: App) -> None:
    before = len(app.env.chat(OWNER_ID).messages)
    await app.owner.send(".bull 1")
    assert len(app.env.chat(OWNER_ID).messages) == before + 2  # the command + one phrase


async def test_phrases_added_at_the_same_moment_are_all_kept_up_to_the_limit(app: App) -> None:
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    bull = app.services.bull
    results = await asyncio.gather(*(bull.add(user.id, f"фраза {n}") for n in range(MAX_CUSTOM + 5)), return_exceptions=True)
    assert len([r for r in results if isinstance(r, BullLimitError)]) == 5
    assert sorted(r for r in results if isinstance(r, int)) == list(range(1, MAX_CUSTOM + 1)), "each phrase got a number of its own"
    kept = await bull.custom(user.id)
    assert len(set(kept)) == MAX_CUSTOM
    assert await bull.add(user.id, kept[4]) == 5, "a phrase that is already there is not an error, even in a full list"
    assert await asyncio.gather(*(bull.delete(user.id, 1) for _ in range(3))) == [True] * 3
    assert await bull.custom(user.id) == kept[3:]
    assert not await bull.delete(user.id, 0) and not await bull.delete(user.id, 1000)
