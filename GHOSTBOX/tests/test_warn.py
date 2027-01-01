"""`.warn 3`: the other person has three more messages, then a mute without an end."""

from __future__ import annotations

import asyncio

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteBusinessMessages, EditMessageText, SendMessage

from app.integrations.telegram import ChatSender
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts, modes_on


def said_to_partner(app: App) -> list[str]:
    return [call.text for call in app.env.calls.all(SendMessage) if call.chat_id == PARTNER_ID]


def shown(app: App) -> list[str]:
    """What the warning in the chat said after every change."""
    return [c.text for c in app.env.calls.all(EditMessageText) if c.chat_id == PARTNER_ID and c.business_connection_id == CONNECTION_ID]


async def partner_writes(app: App, text: str = "привет") -> bool:
    """True = the message was deleted."""
    before = app.env.calls.count(DeleteBusinessMessages)
    await app.partner_in_business_chat().send(text)
    return app.env.calls.count(DeleteBusinessMessages) > before


async def test_three_messages_and_then_a_mute_until_unmute(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".warn 3")
    assert app.env.calls.count(DeleteBusinessMessages) == 1, "the command goes at once"
    (warning,) = said_to_partner(app)
    assert "3 сообщения" in warning
    assert ".unwarn" in dm_texts(app)[-1]
    assert not await partner_writes(app) and not await partner_writes(app)
    await owner.send("сам пишу")
    assert await modes_on(app) == ["warn"], "the owner's own messages do not count"
    assert not await partner_writes(app), "the third one stays too"
    assert await modes_on(app) == ["mute"]
    assert ".unmute" in dm_texts(app)[-1] and "навсегда" in dm_texts(app)[-1]
    await app.restart()
    assert await partner_writes(app) and await partner_writes(app)
    assert len(said_to_partner(app)) == 1
    await app.owner_in_business_chat().send(".unmute")
    for _ in range(4):
        assert not await partner_writes(app), "the warning does not come back"


async def test_three_without_a_number_and_a_new_warning_counts_anew(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".warn")
    assert "3 сообщения" in said_to_partner(app)[-1]
    await partner_writes(app)
    await app.owner_in_business_chat().send(".warn 1")
    assert "1 сообщение" in said_to_partner(app)[-1]
    assert not await partner_writes(app)
    assert await partner_writes(app)


async def test_a_warning_can_be_taken_back_and_gives_a_muted_person_a_chance(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".warn 1")
    await owner.send(".unwarn")
    assert not await modes_on(app)
    await owner.send(".mute")
    await owner.send(".warn 1")
    assert await modes_on(app) == ["warn"]
    assert not await partner_writes(app)
    assert await partner_writes(app)
    await owner.send(".unmute")
    await owner.send(".warn 2")
    await owner.send(".mute")
    assert await modes_on(app) == ["mute"], "the mute takes the place of the warning"


async def test_messages_at_the_same_time_are_all_counted(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".warn 5")
    await asyncio.gather(*(app.partner_in_business_chat().send(str(i)) for i in range(5)))
    assert await modes_on(app) == ["mute"]
    assert sum(".unmute" in text for text in dm_texts(app)) == 1


@pytest.mark.parametrize("wrong", ["0", "101", "-1", "три", "3 4"])
async def test_wrong_numbers_warn_nobody(app: App, wrong: str) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(f".warn {wrong}")
    assert not said_to_partner(app) and not await modes_on(app)


async def test_nothing_is_promised_without_the_right_to_delete(app: App) -> None:
    await connect(app)
    info = await app.services.business.get(CONNECTION_ID)
    assert info is not None
    info.rights["can_delete_all_messages"] = False
    await app.owner_in_business_chat().send(".warn 3")
    assert not said_to_partner(app) and not await modes_on(app)
    assert "Удаление сообщений" in dm_texts(app)[-1]


async def test_the_number_in_the_chat_goes_down_by_itself(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".warn 3")
    warning = app.partner_in_business_chat().chat.messages[-1].message_id
    for left in ("2 сообщения", "1 сообщение", "закончились"):
        await partner_writes(app)
        assert left in shown(app)[-1]
    await partner_writes(app)
    assert len(shown(app)) == 3 and {c.message_id for c in app.env.calls.all(EditMessageText) if c.chat_id == PARTNER_ID} == {warning}
    assert len(said_to_partner(app)) == 1, "no new messages"


async def test_the_warning_in_the_chat_says_when_it_is_taken_back(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".warn 3")
    await owner.send(".unwarn")
    assert "снято" in shown(app)[-1]
    await owner.send(".warn 3")
    await owner.send(".mute")
    assert "закончились" in shown(app)[-1]
    await owner.send(".unmute")
    await owner.send(".warn 3")
    await partner_writes(app)
    await owner.send(".warn 5")
    assert "снято" in shown(app)[-1], "the old warning does not go on promising its number"
    await partner_writes(app)
    assert "4 сообщения" in shown(app)[-1]


async def test_fast_messages_end_with_the_true_number(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".warn 9")
    await asyncio.gather(*(app.partner_in_business_chat().send(str(i)) for i in range(5)))
    assert "4 сообщения" in shown(app)[-1]


async def test_the_mute_comes_even_if_the_number_cannot_be_changed(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".warn 2")

    async def refuse(self, message_id, text, entities=None):  # type: ignore[no-untyped-def]
        raise TelegramBadRequest(EditMessageText(text="x"), "Bad Request: message can't be edited")

    monkeypatch.setattr(ChatSender, "edit_text", refuse)
    assert not await partner_writes(app) and not await partner_writes(app)
    assert await partner_writes(app)
