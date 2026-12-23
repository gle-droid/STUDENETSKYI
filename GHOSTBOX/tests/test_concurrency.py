"""A backlog of updates from one new user is handled at once and must not collide (e.g. after a move to an empty database)."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from typing import Any

import pytest
from aiogram.methods import DeleteBusinessMessages
from aiogram.types import Chat as TgChat
from aiogram.types import User as TgUser
from sqlalchemy import func, select

from app.commands.implementations.groups import MUTE
from app.database.database import Database
from app.database.models import AISettings, BusinessConnection, Chat, GroupMember, StoredMessage, User
from app.database.repositories import AISettingsRepo, ChatRepo, ConnectionRepo, GroupMemberRepo, MessageRepo, UserRepo
from app.services.chat_modes import BAN, STALK, VANISH, Mode
from app.utils.recent import RecentDict
from tests.conftest import CONNECTION_ID, OWNER_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts, owner_user_id


async def test_new_user_connection_and_chat_are_created_once(db: Database) -> None:
    now = datetime.now(UTC)
    barrier = asyncio.Barrier(8)

    async def update() -> tuple[bool, bool, bool]:
        async with db.session() as s:
            await s.scalar(select(func.count(User.id)))
            await barrier.wait()
            user, new_user = await UserRepo(s).upsert(777, "u", "U", None, "ru")
            _, previous = await ConnectionRepo(s).upsert("conn", user.id, 777, True, {"can_reply": True}, now)
            _, new_chat = await ChatRepo(s).touch(user.id, 5, "T", None, "private", "conn", True, now)
        return new_user, previous is None, new_chat

    results = await asyncio.gather(*(update() for _ in range(8)))
    assert [sum(column) for column in zip(*results, strict=True)] == [1, 1, 1], "exactly one update creates each row"
    async with db.session() as s:
        for model in (User, BusinessConnection, Chat):
            assert await s.scalar(select(func.count(model.id))) == 1


async def test_the_first_message_member_and_ai_settings_are_stored_once(db: Database) -> None:
    now = datetime.now(UTC)
    async with db.session() as s:
        user, _ = await UserRepo(s).upsert(777, "u", "U", None, "ru")
    barrier = asyncio.Barrier(8)

    async def update() -> tuple[int | None, int]:
        async with db.session() as s:
            await s.scalar(select(func.count(User.id)))
            await barrier.wait()
            values = {"user_id": user.id, "chat_id": 5, "message_id": 1, "is_outgoing": False, "timestamp": now}
            stored = await MessageRepo(s).add(**values, text="привет")
            await GroupMemberRepo(s).upsert(-100, 5, "Name", "N")
            settings = await AISettingsRepo(s).get_or_create(user.id)
        return stored, settings.id

    results = await asyncio.gather(*(update() for _ in range(8)))
    assert len([row for row, _ in results if row is not None]) == 1, "the others learn that the message is already stored"
    assert len({settings for _, settings in results}) == 1
    async with db.session() as s:
        for model in (StoredMessage, GroupMember, AISettings):
            assert await s.scalar(select(func.count(model.id))) == 1
        assert await GroupMemberRepo(s).find_by_username(-100, "NAME") is not None


async def test_the_owner_of_a_chat_is_read_once_a_minute_and_forgotten_with_their_data(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await app.owner.send("/start")
    users = app.services.users
    user = await users.get_by_telegram_id(OWNER_ID)
    assert user is not None
    users.forget(user.id)
    reads = 0
    get = UserRepo.get

    async def counted(repo: UserRepo, user_id: int) -> User | None:
        nonlocal reads
        reads += 1
        await asyncio.sleep(0.02)
        return await get(repo, user_id)

    monkeypatch.setattr(UserRepo, "get", counted)
    for _ in range(5):
        found = await users.get(user.id)
        assert found is not None and found.telegram_id == OWNER_ID
    assert reads == 1

    await users.register(TgUser(id=OWNER_ID, is_bot=False, first_name="Новое имя"))
    found = await users.get(user.id)
    assert found is not None and found.first_name == "Новое имя", "a change of the name is seen at once"


async def test_deleted_data_does_not_come_back_from_the_memory(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await app.owner.send("/start")
    users = app.services.users
    user = await users.get_by_telegram_id(OWNER_ID)
    assert user is not None and user.first_name
    users.forget(user.id)
    was_read, wiped = asyncio.Event(), asyncio.Event()
    get = UserRepo.get

    async def slow(repo: UserRepo, user_id: int) -> User | None:
        found = await get(repo, user_id)
        if not was_read.is_set():
            was_read.set()
            await wiped.wait()
        return found

    monkeypatch.setattr(UserRepo, "get", slow)
    late = asyncio.create_task(users.get(user.id))  # an update that began before the deletion and ends after it
    await was_read.wait()
    await app.services.privacy.wipe_user(user.id)
    wiped.set()
    await late
    now = await users.get(user.id)
    assert now is None or (now.telegram_id, now.first_name, now.username) == (OWNER_ID, None, None), "only the trial and Pro are kept"


async def test_messages_of_one_chat_that_come_together_write_it_down_once(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    business = app.services.business
    info = await business.get(CONNECTION_ID)
    assert info is not None
    writes = 0
    touch = ChatRepo.touch

    async def counted(repo: ChatRepo, *args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal writes
        writes += 1
        await asyncio.sleep(0.02)
        return await touch(repo, *args, **kwargs)

    monkeypatch.setattr(ChatRepo, "touch", counted)
    chat = TgChat(id=PARTNER_ID, type="private", first_name="Марина")
    states = await asyncio.gather(*(business.touch_chat(info, chat) for _ in range(20)))
    assert writes == 1 and {state.title for state in states} == {"Марина"}
    assert [state.created for state in states].count(True) == 1, "the owner is told about a new chat once"


async def test_a_chat_forbidden_during_a_message_stays_forbidden(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    business = app.services.business
    info = await business.get(CONNECTION_ID)
    assert info is not None
    chat = TgChat(id=PARTNER_ID, type="private", first_name="Марина")
    await business.touch_chat(info, chat)
    business._forget_chats(info.user_id)
    assert await business.is_chat_allowed(info.user_id, PARTNER_ID)
    was_read, forbidden = asyncio.Event(), asyncio.Event()
    get = ChatRepo.get

    async def slow(repo: ChatRepo, user_id: int, chat_id: int) -> Chat | None:
        found = await get(repo, user_id, chat_id)
        if not was_read.is_set():
            was_read.set()
            await forbidden.wait()
        return found

    monkeypatch.setattr(ChatRepo, "get", slow)
    message = asyncio.create_task(business.touch_chat(info, chat))
    await was_read.wait()
    await business.set_chat_allowed(info.user_id, PARTNER_ID, False)
    forbidden.set()
    await message
    assert not (await business.touch_chat(info, chat)).is_allowed, "the state read before the change is not kept"
    assert not await business.is_chat_allowed(info.user_id, PARTNER_ID)
    await business.set_chat_mode(info.user_id, "all")
    assert await business.is_chat_allowed(info.user_id, PARTNER_ID) and (await business.touch_chat(info, chat)).is_allowed


async def test_a_change_of_the_connection_is_seen_at_once(app: App) -> None:
    await connect(app)
    business, owner = app.services.business, app.owner_in_business_chat()
    info = await business.get(CONNECTION_ID)
    assert info is not None and info.is_enabled and info.can("can_reply")
    await owner.disable_business_connection()
    info = await business.get(CONNECTION_ID)
    assert info is not None and not info.is_enabled
    await owner.enable_business_connection()
    info = await business.get(CONNECTION_ID)
    assert info is not None and info.is_enabled


def test_notes_in_memory_do_not_grow_without_end() -> None:
    notes: RecentDict[int, str] = RecentDict(3)
    for number in range(5):
        notes[number] = "x"
    assert list(notes) == [2, 3, 4]
    notes[2] = "written again"
    notes[5] = "x"
    assert list(notes) == [4, 2, 5], "what was written last stays"
    assert notes.setdefault(6, "y") == "y" and len(notes) == 3
    assert notes.pop(6) == "y" and notes.get(6) is None


async def test_words_forbidden_at_the_same_moment_are_all_kept(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    words = [f"слово{number}" for number in range(6)]
    await asyncio.gather(*(owner.send(f".ban {word}") for word in words))
    enabled, config = await app.services.modes.get(await owner_user_id(app), PARTNER_ID, BAN)
    assert enabled and sorted(config["words"]) == words

    await asyncio.gather(*(owner.send(f".unban {word}") for word in words[:4]))
    enabled, config = await app.services.modes.get(await owner_user_id(app), PARTNER_ID, BAN)
    assert enabled and sorted(config["words"]) == words[4:]


async def test_every_message_deleted_by_a_filter_is_counted(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".ban спам")
    partner = app.partner_in_business_chat()
    await asyncio.gather(*(partner.send(f"спам номер {number}") for number in range(8)))
    assert app.env.calls.count(DeleteBusinessMessages) == 1 + 8, "the command and the eight messages"
    _, config = await app.services.modes.get(await owner_user_id(app), PARTNER_ID, BAN)
    assert config["count"] == 8


async def test_a_return_after_a_silence_is_reported_once(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    long_ago = int(time.time()) - 3 * 86400
    await app.services.modes.set(user_id, PARTNER_ID, STALK, True, {"last": long_ago, "name": "Старое имя", "username": "old"})
    partner = app.partner_in_business_chat()
    await asyncio.gather(*(partner.send(text) for text in ("привет", "это я", "ты тут?")))
    texts = dm_texts(app)
    for part in ("тишины", "Старое имя", "@old"):
        assert sum(part in text for text in texts) == 1, part


async def test_a_new_mute_survives_the_end_of_the_old_one(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    user_id, modes = await owner_user_id(app), app.services.modes
    await modes.set(user_id, PARTNER_ID, MUTE, True, {"until": int(time.time()) - 1})
    active = modes.active

    async def then_muted_again(*args: Any) -> Mode:
        """The owner sends `.mute 10m` right after the end of the old mute has been noticed."""
        over = await active(*args)
        if args[-1] == MUTE:
            monkeypatch.setattr(modes, "active", active)
            await app.owner_in_business_chat().send(".mute 10m")
        return over

    monkeypatch.setattr(modes, "active", then_muted_again)
    await app.partner_in_business_chat().send("привет")
    assert await modes.is_active(user_id, PARTNER_ID, MUTE)


async def test_changing_the_time_forgets_no_message_that_must_vanish(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".ghost 5m")
    await asyncio.gather(*(owner.send(text) for text in ("раз", "два", ".ghost 1m", "три", "четыре")))
    _, config = await app.services.modes.get(await owner_user_id(app), PARTNER_ID, VANISH)
    assert config["delay"] == 60 and len(config["pending"]) == 4
