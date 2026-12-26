""".del: delete the last N messages in a business chat, from both sides."""

from __future__ import annotations

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteBusinessMessages

from app.commands.errors import UsageError
from app.commands.implementations.del_messages import parse_del
from app.commands.parser import parse_command
from tests.conftest import CONNECTION_ID, App
from tests.test_business import connect, dm_texts


@pytest.mark.parametrize(("command", "count"), [(".del 1", 1), (".del 10", 10), (".del 100", 100)])
def test_parse_good(command: str, count: int) -> None:
    parsed = parse_command(command)
    assert parsed is not None and parse_del(parsed) == count


@pytest.mark.parametrize("command", [".del", ".del 0", ".del 101", ".del x", ".del 2 3", ".del -1", ".del 1.5"])
def test_parse_bad(command: str) -> None:
    parsed = parse_command(command)
    assert parsed is not None
    with pytest.raises(UsageError):
        parse_del(parsed)


def in_chat(app: App) -> list[str | None]:
    return [m.text for m in app.owner_in_business_chat().chat.messages]


async def test_deletes_the_last_messages_of_both_sides(app: App) -> None:
    await connect(app)
    chat, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    await chat.send("раз")
    await partner.send("два")
    await chat.send("три")
    await partner.send("четыре")
    assert in_chat(app) == ["раз", "два", "три", "четыре"]
    before = app.env.calls.count(DeleteBusinessMessages)
    await chat.send(".del 2")
    assert in_chat(app) == ["раз", "два"], "the two newest and the command are gone"
    assert app.env.calls.count(DeleteBusinessMessages) > before
    assert "2" in dm_texts(app)[-1]


async def test_without_the_right_nothing_is_deleted(app: App) -> None:
    await connect(app)
    info = await app.services.business.get(CONNECTION_ID)
    assert info is not None
    info.rights["can_delete_all_messages"] = False
    chat, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    await partner.send("останусь")
    await chat.send(".del 1")
    assert "останусь" in in_chat(app)
    assert "Удаление сообщений" in dm_texts(app)[-1]


async def test_own_deletion_is_not_reported_as_the_partner_deleting(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete")
    partner = app.partner_in_business_chat()
    await partner.send("первое")
    await partner.send("второе")
    sent = len(app.owner_dm().messages)
    await app.owner_in_business_chat().send(".del 2")
    new = [m.text for m in app.owner_dm().messages[sent:] if m.text]
    assert len(new) == 1 and "2" in new[0], f"only the confirmation, no antidelete notice: {new}"


async def test_falls_back_to_one_by_one_when_a_batch_is_rejected(app: App) -> None:
    """Telegram rejects the whole batch if one id can't be deleted (e.g. the command already gone).

    The command deletes each message on its own then, so the rest still go.
    """
    await connect(app)
    app.env.on(DeleteBusinessMessages).where(lambda call: len(call.message_ids) > 1).raises(
        TelegramBadRequest, "Bad Request: message can't be deleted"
    )
    chat, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    await chat.send("раз")
    await partner.send("два")
    await chat.send("три")
    await chat.send(".del 2")
    assert in_chat(app) == ["раз"], f"the batch was rejected, so each id must be deleted on its own: {in_chat(app)}"
