""".anim: a message made of symbols that moves."""

from __future__ import annotations

import asyncio
import unicodedata

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import EditMessageText, SendMessage

from app.commands.implementations.anim import NAMES, PICTURES
from app.services.animations import HEIGHT, WIDTH, frames
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts, owner_user_id


async def finished(app: App) -> None:
    for _ in range(300):
        if not app.services.tasks.count():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the animation does not end")


@pytest.mark.parametrize("emoji", list(PICTURES))
def test_every_frame_has_the_same_size_and_survives_telegram(emoji: str) -> None:
    pictures = frames(emoji)
    assert 30 <= len(pictures) <= 45
    for before, text in zip(("", *pictures), pictures, strict=False):
        assert text != before, "Telegram refuses an edit that changes nothing"
        assert text == text.strip(), "Telegram cuts the spaces at the edges"
        assert {unicodedata.east_asian_width(s) for s in text if s != "\n"} <= {"W", "F"}, "a narrow symbol would shift the line"
        assert max(text) <= "\uffff", "the entity counts such a symbol as two"
        assert [len(line) for line in text.split("\n")] == [WIDTH] * HEIGHT


def test_names_do_not_repeat() -> None:
    assert len(NAMES) == sum(len(names.split()) + 1 for names in PICTURES.values())


async def test_one_message_goes_through_all_the_frames(app: App) -> None:
    await connect(app)
    app.services.anim.frame_seconds = 0
    await app.owner_in_business_chat().send(".anim сердце")
    await finished(app)
    sent = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    edits = [c for c in app.env.calls.all(EditMessageText) if c.chat_id == PARTNER_ID]
    assert (sent[0].text, *[c.text for c in edits]) == frames("❤") and len(sent) == 1
    assert len({c.message_id for c in edits}) == 1
    assert all(c.business_connection_id == CONNECTION_ID and c.entities[0].type == "pre" for c in [*sent, *edits])


async def test_it_goes_slower_when_telegram_asks(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    app.services.anim.frame_seconds = 0
    monkeypatch.setattr("app.services.anim_service.SLOW_EDIT", -1)
    await app.owner_in_business_chat().send(".anim пончик")
    await finished(app)
    shown = [c.text for c in app.env.calls.all(EditMessageText) if c.chat_id == PARTNER_ID]
    pictures = frames("🍩")
    assert len(shown) == len(pictures) // 2 and shown[-1] == pictures[-1]


async def test_equal_pictures_are_not_sent_twice_when_frames_are_left_out(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    app.services.anim.frame_seconds = 0
    monkeypatch.setattr("app.services.anim_service.SLOW_EDIT", -1)
    monkeypatch.setattr("app.services.anim_service.frames", lambda _: ("a", "b", "c", "b", "d"))
    await app.owner_in_business_chat().send(".anim пончик")
    await finished(app)
    assert [c.text for c in app.env.calls.all(EditMessageText) if c.chat_id == PARTNER_ID] == ["b", "d"]


async def test_one_at_a_time_and_stop(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".anim огонь")
    await asyncio.sleep(0.05)
    app.services.dispatcher._last_use.clear()
    await app.owner_in_business_chat().send(".anim кот")
    assert "ещё идёт" in dm_texts(app)[-1]
    await app.owner_in_business_chat().send(".stop")
    assert not app.services.tasks.find(await owner_user_id(app))


async def test_a_deleted_message_ends_it_quietly(app: App, caplog: pytest.LogCaptureFixture) -> None:
    await connect(app)
    app.services.anim.frame_seconds = 0
    app.env.on(EditMessageText).raises(TelegramBadRequest, "Bad Request: message to edit not found")
    before = len(dm_texts(app))
    await app.owner_in_business_chat().send(".anim куб")
    await finished(app)
    assert len(dm_texts(app)) == before and "crashed" not in caplog.text
    assert app.env.calls.count(EditMessageText) == 1


async def test_the_list_goes_to_the_owner(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".anim list")
    assert ".anim пончик" in dm_texts(app)[-1]
    assert not [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
