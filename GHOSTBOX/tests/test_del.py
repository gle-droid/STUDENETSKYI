""".del: delete the last N messages in a business chat, from both sides."""

from __future__ import annotations

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteBusinessMessages

from app.commands.errors import UsageError
from app.commands.implementations.del_messages import parse_del
from app.commands.parser import parse_command
from tests.conftest import CONNECTION_ID, App
from tests.test_business import connect, dm_texts, owner_user_id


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
    await app.owner_in_business_chat().send(".antidelete on")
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


async def test_messages_of_other_chats_are_never_touched(app: App) -> None:
    """Message ids are numbered per account, not per chat: the ids in between belong to other chats."""
    await connect(app)
    asked: list[int] = []
    app.env.on(DeleteBusinessMessages).where(lambda call: bool(asked.extend(call.message_ids))).raises(TelegramBadRequest, "never")
    chat, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    other = app.env.user(3003).in_(3003, business=CONNECTION_ID)
    await chat.send("раз")
    await partner.send("два")
    await other.send("чужой чат 1")
    await other.send("чужой чат 2")
    await partner.send("три")
    foreign = {m.message_id for m in other.chat.messages}
    await other.send("чужой чат 3")
    foreign |= {m.message_id for m in other.chat.messages}
    await chat.send(".del 2")
    assert not foreign & set(asked), "an id of another chat was sent for deletion"
    assert in_chat(app) == ["раз"]


async def test_the_answer_tells_how_many_were_really_deleted(app: App) -> None:
    await connect(app)
    partner = app.partner_in_business_chat()
    await partner.send("старое")
    await partner.send("новое")
    old = app.owner_in_business_chat().chat.messages[0].message_id
    app.env.on(DeleteBusinessMessages).where(lambda call: old in call.message_ids).raises(
        TelegramBadRequest, "Bad Request: message can't be deleted"
    )
    await app.owner_in_business_chat().send(".del 2")
    assert in_chat(app) == ["старое"]
    assert "1 из 2" in dm_texts(app)[-1]


async def test_nothing_known_means_nothing_deleted(app: App) -> None:
    """After a restart without the archive the bot knows no messages: it says so and does not guess."""
    await connect(app)
    await app.partner_in_business_chat().send("до перезапуска")
    app.services.context_cache.clear_owner(await owner_user_id(app))
    await app.owner_in_business_chat().send(".del 5")
    assert in_chat(app) == ["до перезапуска"]
    assert "Ничего не удалил" in dm_texts(app)[-1]


async def test_the_archive_helps_after_a_restart(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.partner_in_business_chat().send("раз")
    await app.partner_in_business_chat().send("два")
    app.services.context_cache.clear_owner(await owner_user_id(app))
    await app.owner_in_business_chat().send(".del 1")
    assert in_chat(app) == ["раз"]
