"""Updates about one message are handled in the order Telegram sent them, however slow the first one is.

aiogram gives every update its own task, so without this order a message deleted right after it
was sent could be marked as deleted before it was saved — and its text would be lost.
"""

from __future__ import annotations

import asyncio
import time

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import CopyMessage, SendMessage

from app.database.repositories import MessageRepo
from app.services import update_order
from app.services.message_store import MessageStore
from app.services.update_order import MessageOrder
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts, owner_user_id


async def stored(app: App, message_id: int):  # type: ignore[no-untyped-def]
    user_id = await owner_user_id(app)
    async with app.services.db.session() as s:
        return await MessageRepo(s).get(user_id, PARTNER_ID, message_id)


@pytest.fixture
def slow_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """Saving a new message takes a while (a busy disk)."""
    store = MessageStore.store

    async def slow(self: MessageStore, **kwargs):  # type: ignore[no-untyped-def]
        await asyncio.sleep(0.3)
        return await store(self, **kwargs)

    monkeypatch.setattr(MessageStore, "store", slow)


async def quick(app: App, text: str, *, edits: tuple[str, ...] = (), delete: bool = True) -> int:
    """A message that is edited and deleted before the bot has finished with it."""
    partner = app.partner_in_business_chat()
    first = asyncio.create_task(partner.send(text))
    while not (found := [m for m in partner.chat.messages if m.text == text]):
        await asyncio.sleep(0.005)
    message = found[-1]
    updates = [first]
    for new in edits:
        updates.append(asyncio.create_task(partner.edit(message, new)))
        await asyncio.sleep(0.02)
    if delete:
        updates.append(asyncio.create_task(app.owner_in_business_chat().delete_business_messages([message.message_id])))
    await asyncio.gather(*updates)
    await asyncio.sleep(0.15)
    return message.message_id


async def test_a_message_deleted_at_once_is_still_reported(app: App, slow_store: None) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    message_id = await quick(app, "сейчас сотру")
    row = await stored(app, message_id)
    assert row is not None and row.deleted_at is not None
    assert any("Удалённое сообщение" in text and "сейчас сотру" in text for text in dm_texts(app)), dm_texts(app)


async def test_edits_are_kept_in_order(app: App, slow_store: None) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    message_id = await quick(app, "раз", edits=("два", "три"), delete=False)
    row = await stored(app, message_id)
    assert row is not None and row.text == "три"
    assert [entry["text"] for entry in row.edit_history] == ["раз", "два"]
    notices = [text for text in dm_texts(app) if "Сообщение изменено" in text]
    assert len(notices) == 2 and "раз" in notices[0] and "три" in notices[1]


async def test_deletion_does_not_wait_for_slow_sending(app: App) -> None:
    """The message is saved first; ghost mode's copy, which may hang for a minute, comes after."""
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.owner_in_business_chat().send(".ghost")
    release = asyncio.Event()
    copy = app.services.ghost.copy_to_owner

    async def hanging(*args, **kwargs):  # type: ignore[no-untyped-def]
        await release.wait()
        return await copy(*args, **kwargs)

    app.services.ghost.copy_to_owner = hanging  # type: ignore[method-assign]
    partner = app.partner_in_business_chat()
    sending = asyncio.create_task(partner.send("пока копия едет"))
    while not [m for m in partner.chat.messages if m.text == "пока копия едет"]:
        await asyncio.sleep(0.005)
    message = partner.chat.messages[-1]
    started = time.monotonic()
    await app.owner_in_business_chat().delete_business_messages([message.message_id])
    assert time.monotonic() - started < 1.5
    row = await stored(app, message.message_id)
    assert row is not None and row.deleted_at is not None
    release.set()
    await sending


async def test_storage_trouble_does_not_stop_the_other_functions(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.exc import OperationalError

    async def broken(self: MessageStore, **kwargs):  # type: ignore[no-untyped-def]
        raise OperationalError("INSERT", {}, Exception("database is locked"))

    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.owner_in_business_chat().send(".echo")
    monkeypatch.setattr(MessageStore, "store", broken)
    partner = app.partner_in_business_chat()
    await partner.send("повтори")
    assert [m.text for m in partner.chat.messages].count("повтори") == 2


async def test_ghost_copy_failure_keeps_the_message(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.owner_in_business_chat().send(".ghost")
    with (
        app.env.on(CopyMessage).raises(TelegramNetworkError, "timeout"),
        app.env.on(SendMessage).raises(TelegramNetworkError, "timeout"),
    ):
        app.services.ghost.bot = app.env.bot
        await app.partner_in_business_chat().send("важное")
    row = await stored(app, app.partner_in_business_chat().chat.messages[-1].message_id)
    assert row is not None and row.text == "важное"


async def test_nothing_is_left_behind(app: App) -> None:
    """The queue forgets a message as soon as its last update is handled."""
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await quick(app, "а", edits=("б",))
    assert len(app.services.order) == 0


async def test_a_stuck_update_does_not_hold_the_next_ones_for_ever(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_order, "WAIT_LIMIT", 0.05)
    order = MessageOrder()
    stuck = order.join(CONNECTION_ID, 1, 1)
    other = order.join(CONNECTION_ID, 1, 2)
    await asyncio.wait_for(other.wait(), 0.02)
    started = time.monotonic()
    following = order.join(CONNECTION_ID, 1, 1)
    await following.wait()
    await order.settled(CONNECTION_ID, 1, [1])
    assert 0.05 <= time.monotonic() - started < 1
    stuck.done()
    following.done()
    other.done()
    assert len(order) == 0
