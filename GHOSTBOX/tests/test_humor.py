"""Humor: .bull sends phrases."""

from __future__ import annotations

from tests.conftest import OWNER_ID, App


async def test_bull_sends_phrases(app: App) -> None:
    before = len(app.env.chat(OWNER_ID).messages)
    await app.owner.send(".bull 1")
    assert len(app.env.chat(OWNER_ID).messages) == before + 2  # the command + one phrase
