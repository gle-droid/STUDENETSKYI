"""A backlog of updates from one new user is handled at once and must not collide (e.g. after a move to an empty database)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.database.database import Database
from app.database.models import BusinessConnection, Chat, User
from app.database.repositories import ChatRepo, ConnectionRepo, UserRepo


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
