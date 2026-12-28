""".anim: a message made of symbols that moves."""

from __future__ import annotations

import asyncio
import unicodedata
from itertools import pairwise

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import EditMessageText, SendMessage

from app.commands.implementations.anim import NAMES, PICTURES
from app.services import animations_dots
from app.services.animations import SIZE, frames
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts, owner_user_id


async def finished(app: App) -> None:
    for _ in range(300):
        if not app.services.tasks.count():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the animation does not end")


@pytest.mark.parametrize("emoji", list(PICTURES))
def test_every_frame_is_a_full_square_of_emoji(emoji: str) -> None:
    pictures = frames(emoji)
    assert 35 <= len(pictures) <= 45
    assert len(edits_of(pictures)) >= 15, "it hardly moves"
    for text in pictures:
        assert [len(line) for line in text.split("\n")] == [SIZE] * SIZE
        assert {unicodedata.east_asian_width(s) for s in text if s != "\n"} == {"W"}, "not an emoji by itself: the line would shift"


@pytest.mark.parametrize("emoji", list(PICTURES))
def test_every_frame_of_dots_is_a_full_square_of_braille(emoji: str) -> None:
    pictures = animations_dots.frames(emoji)
    assert 50 <= len(pictures) <= 60 and len(edits_of(pictures)) >= 25
    for text in pictures:
        assert [len(line) for line in text.split("\n")] == [animations_dots.COLUMNS] * animations_dots.ROWS
        assert all(s == "\n" or "\u2800" <= s <= "\u28ff" for s in text)


async def test_the_word_emoji_makes_it_colourful(app: App) -> None:
    await connect(app)
    app.services.anim.frame_seconds = {"dots": 0, "emoji": 0}
    await app.owner_in_business_chat().send(".anim салют эмодзи")
    await finished(app)
    sent = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    assert [c.text for c in sent] == [frames("🎆")[0]] and not sent[0].entities


async def test_many_animations_at_once_go_slower(app: App) -> None:
    await connect(app)
    app.services.anim.frame_seconds = {"dots": 0, "emoji": 0}
    app.services.anim.running = 10  # with this one 11: every third frame
    await app.owner_in_business_chat().send(".anim пончик")
    await finished(app)
    shown = [c.text for c in app.env.calls.all(EditMessageText) if c.chat_id == PARTNER_ID]
    pictures = animations_dots.frames("🍩")
    assert len(shown) == -(-(len(pictures) - 1) // 3) and shown[-1] == pictures[-1]
    assert app.services.anim.running == 10


def edits_of(pictures: tuple[str, ...]) -> list[str]:
    """Telegram refuses an edit that changes nothing, so a picture that stands still is not sent again."""
    return [text for before, text in pairwise(pictures) if text != before]


def test_names_do_not_repeat() -> None:
    assert len(NAMES) == sum(len(names.split()) + 1 for names in PICTURES.values())


async def test_one_message_goes_through_all_the_frames(app: App) -> None:
    await connect(app)
    app.services.anim.frame_seconds = {"dots": 0, "emoji": 0}
    await app.owner_in_business_chat().send(".anim сердце")
    await finished(app)
    sent = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    edits = [c for c in app.env.calls.all(EditMessageText) if c.chat_id == PARTNER_ID]
    pictures = animations_dots.frames("❤")
    assert [c.text for c in sent] == [pictures[0]] and [c.text for c in edits] == edits_of(pictures)
    assert all(c.entities[0].type == "pre" and c.entities[0].length == len(c.text) for c in [*sent, *edits])
    assert len({c.message_id for c in edits}) == 1
    assert all(c.business_connection_id == CONNECTION_ID for c in [*sent, *edits])


async def test_it_goes_slower_when_telegram_asks(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    app.services.anim.frame_seconds = {"dots": 0, "emoji": 0}
    monkeypatch.setattr("app.services.anim_service.SLOW_EDIT", -1)
    await app.owner_in_business_chat().send(".anim пончик")
    await finished(app)
    shown = [c.text for c in app.env.calls.all(EditMessageText) if c.chat_id == PARTNER_ID]
    pictures = animations_dots.frames("🍩")
    assert len(shown) == (len(pictures) + 1) // 2 and shown[-1] == pictures[-1]


async def test_equal_pictures_are_not_sent_twice_when_frames_are_left_out(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    app.services.anim.frame_seconds = {"dots": 0, "emoji": 0}
    monkeypatch.setattr("app.services.anim_service.SLOW_EDIT", -1)
    monkeypatch.setattr("app.services.anim_service.pictures_of", lambda *_: ("a", "b", "c", "b", "d"))
    await app.owner_in_business_chat().send(".anim пончик")
    await finished(app)
    assert [c.text for c in app.env.calls.all(EditMessageText) if c.chat_id == PARTNER_ID] == ["b", "d"]


async def test_one_at_a_time_and_stop(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".anim огонь")
    await asyncio.sleep(0.05)
    app.services.dispatcher._last_use.clear()
    await app.owner_in_business_chat().send(".anim салют")
    assert "ещё идёт" in dm_texts(app)[-1]
    await app.owner_in_business_chat().send(".stop")
    assert not app.services.tasks.find(await owner_user_id(app))


async def test_a_deleted_message_ends_it_quietly(app: App, caplog: pytest.LogCaptureFixture) -> None:
    await connect(app)
    app.services.anim.frame_seconds = {"dots": 0, "emoji": 0}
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
