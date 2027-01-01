""".bull: quick, rude and without the same joke again and again."""

from __future__ import annotations

import asyncio

from aiogram.methods import SendMessage

from app.commands.implementations.humor import BULL_AUTO_GAP
from app.handlers import business
from app.services.bull_service import load_phrases
from tests.conftest import PARTNER_ID, App
from tests.test_business import connect, owner_user_id


def test_there_are_many_phrases_and_they_are_short_enough() -> None:
    phrases = load_phrases()
    assert len(phrases) >= 100 and max(map(len, phrases)) <= 200


async def test_phrases_do_not_come_back_soon(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    prefs = await app.services.settings.prefs(user_id)
    said = [phrase for _ in range(16) for phrase in app.services.bull.pick(user_id, PARTNER_ID, prefs, 3)]
    assert len(set(said)) == len(said) == 48


async def test_bull_answers_the_next_message_after_two_seconds(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".bull")

    async def answers_to(text: str) -> int:
        before = len([c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID])
        await app.partner_in_business_chat().send(text)
        await asyncio.gather(*business._bull_tasks)
        return len([c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]) - before

    business._bull_last.clear()  # other tests write in the same chat
    assert await answers_to("привет")
    for key in business._bull_last:
        business._bull_last[key] -= 2
    assert BULL_AUTO_GAP <= 2 and await answers_to("ну и что")
