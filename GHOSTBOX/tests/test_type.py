""".type: a text that writes itself letter by letter."""

from __future__ import annotations

import asyncio

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteBusinessMessages, EditMessageText, SendMessage
from sqlalchemy import select

from app.database.models import ActiveTask
from app.integrations.telegram import ChatSender
from app.services.anim_service import MAX_STEPS, typed_out
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_anim import finished
from tests.test_business import connect, dm_texts, owner_user_id


def in_chat(app: App, method: type) -> list:  # type: ignore[type-arg]
    return [c for c in app.env.calls.all(method) if c.chat_id == PARTNER_ID and c.business_connection_id == CONNECTION_ID]


@pytest.fixture
async def fast(app: App) -> None:
    await connect(app)
    app.services.anim.frame_seconds = dict.fromkeys(app.services.anim.frame_seconds, 0)


def test_letter_by_letter() -> None:
    assert typed_out("кот да!") == ("к", "ко", "кот", "кот д", "кот да", "кот да!"), "a space alone changes nothing"
    assert typed_out("я") == ("я",)


@pytest.mark.parametrize("emoji", ["👨‍👩‍👧", "👍🏽", "❤️", "🇺🇦", "й", "1️⃣"])
def test_an_emoji_is_one_letter(emoji: str) -> None:
    assert typed_out(f"а{emoji}б") == ("а", f"а{emoji}", f"а{emoji}б")


def test_two_flags_are_two_letters() -> None:
    assert typed_out("🇺🇦🇵🇱") == ("🇺🇦", "🇺🇦🇵🇱")


def test_a_long_text_takes_no_more_steps() -> None:
    text = "слово " * 83
    frames = typed_out(text)
    assert len(frames) <= MAX_STEPS and frames[-1] == text
    assert len(set(frames)) == len(frames)


async def test_the_command_itself_turns_into_the_text(app: App, fast: None) -> None:
    owner = app.owner_in_business_chat()
    await owner.send('.type Привет, "как <b>дела')
    command = owner.chat.messages[-1].message_id
    await finished(app)
    edits = in_chat(app, EditMessageText)
    assert [c.text for c in edits] == list(typed_out('Привет, "как <b>дела'))
    assert {c.message_id for c in edits} == {command} and not any(c.parse_mode for c in edits)
    assert not in_chat(app, SendMessage) and not app.env.calls.count(DeleteBusinessMessages)


async def test_a_command_that_cannot_be_edited_gives_way_to_a_new_message(app: App, fast: None) -> None:
    owner = app.owner_in_business_chat()
    real = ChatSender.edit_text

    async def edit_text(self, message_id, text, entities=None):  # type: ignore[no-untyped-def]
        if message_id == command[0]:
            raise TelegramBadRequest(EditMessageText(text="x"), "Bad Request: message can't be edited")
        await real(self, message_id, text, entities)

    command: list[int] = []
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(ChatSender, "edit_text", edit_text)
        start = app.services.anim.type_text

        async def type_text(target, text, command_id):  # type: ignore[no-untyped-def]
            command.append(command_id)
            return await start(target, text, command_id)

        patched.setattr(app.services.anim, "type_text", type_text)
        await owner.send(".type да")
        await finished(app)
    assert [c.text for c in in_chat(app, SendMessage)] == ["д"] and in_chat(app, EditMessageText)[-1].text == "да"
    assert app.env.calls.last(DeleteBusinessMessages).message_ids == command


async def test_a_refused_command_does_not_stay_in_the_chat(app: App, fast: None) -> None:
    await app.owner_in_business_chat().send(".type")
    assert app.env.calls.count(DeleteBusinessMessages) == 1 and not in_chat(app, EditMessageText)


async def test_in_the_chat_with_the_bot_a_new_message_is_typed(app: App, fast: None) -> None:
    await app.owner.send(".type да")
    await finished(app)
    assert "д" in dm_texts(app) or "да" in dm_texts(app)
    assert app.env.calls.last(EditMessageText).text == "да"


async def test_the_text_of_a_replied_message(app: App, fast: None) -> None:
    partner = app.partner_in_business_chat()
    await partner.send("ау")
    await app.owner_in_business_chat().reply(partner.chat.messages[-1], ".type")
    await finished(app)
    assert in_chat(app, EditMessageText)[-1].text == "ау"


async def test_stop_writes_the_rest_at_once(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".type очень длинный текст")
    await asyncio.sleep(0.05)
    app.services.dispatcher._last_use.clear()
    await app.owner_in_business_chat().send(".type второй")
    assert "ещё пишется" in dm_texts(app)[-1]
    await app.owner_in_business_chat().send(".stop")
    assert not app.services.tasks.find(await owner_user_id(app))
    assert in_chat(app, EditMessageText)[-1].text == "очень длинный текст"


async def test_a_deleted_message_ends_it_quietly(app: App, fast: None, caplog: pytest.LogCaptureFixture) -> None:
    app.env.on(EditMessageText).raises(TelegramBadRequest, "Bad Request: message to edit not found")
    before = len(dm_texts(app))
    await app.owner_in_business_chat().send(".type привет")
    await finished(app)
    assert len(dm_texts(app)) == before and "crashed" not in caplog.text
    assert app.env.calls.count(EditMessageText) == 1


async def test_the_text_is_not_kept_in_the_database(app: App, fast: None) -> None:
    await app.owner_in_business_chat().send(".type тайна")
    await finished(app)
    async with app.services.db.session() as s:
        rows = [row for row in (await s.execute(select(ActiveTask))).scalars() if row.task_type == "type"]
    assert not any("тайна" in str(row.configuration) for row in rows)


async def test_one_goes_letter_by_letter_and_more_leave_room_for_the_rest_of_the_bot(app: App, fast: None) -> None:
    """Telegram takes about 30 requests a second from the whole bot."""
    for others, shown in ((0, ["п", "пр", "при", "прив"]), (1, ["п", "при", "прив"])):
        app.services.anim.running = others
        app.services.dispatcher._last_use.clear()
        before = len(in_chat(app, EditMessageText))
        await app.owner_in_business_chat().send(".type прив")
        await finished(app)
        assert [c.text for c in in_chat(app, EditMessageText)[before:]] == shown


@pytest.mark.parametrize(("seconds", "at_least", "at_most"), [(0.05, 8, 14), (0.0, 30, 40)])
async def test_a_late_answer_of_telegram_does_not_break_the_pace(
    app: App, monkeypatch: pytest.MonkeyPatch, seconds: float, at_least: int, at_most: int
) -> None:
    await connect(app)
    app.services.anim.frame_seconds["type"] = 0.015
    real = ChatSender.edit_text

    async def edit_text(self, *args, **more):  # type: ignore[no-untyped-def]
        await asyncio.sleep(seconds)
        await real(self, *args, **more)

    monkeypatch.setattr(ChatSender, "edit_text", edit_text)
    await app.owner_in_business_chat().send(".type " + "а" * 40)
    await finished(app)
    lengths = [len(c.text) for c in in_chat(app, EditMessageText)]
    assert lengths[-1] == 40 and at_least <= len(lengths) <= at_most


async def test_when_telegram_asks_to_wait_the_rest_comes_at_once(app: App, fast: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.anim_service.SLOW_EDIT", -1)
    await app.owner_in_business_chat().send(".type привет")
    await finished(app)
    assert [c.text for c in in_chat(app, EditMessageText)] == ["п", "пр", "привет"]


async def test_up_to_a_thousand_letters(app: App, fast: None) -> None:
    await app.owner_in_business_chat().send(".type " + "я" * 1000)
    await finished(app)
    assert in_chat(app, EditMessageText)[-1].text == "я" * 1000
    app.services.dispatcher._last_use.clear()
    await app.owner_in_business_chat().send(".type " + "я" * 1001)
    assert "1000" in dm_texts(app)[-1]


def test_a_long_text_is_typed_twice_as_fast() -> None:
    assert len(typed_out("я" * 100)) == 100
    assert 90 <= len(typed_out("я" * 199)) <= 100
    for length in (200, 500, 1000):
        assert 40 <= len(typed_out("я" * length)) <= 50, length
