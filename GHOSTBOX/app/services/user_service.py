"""User registration and lookup."""

from __future__ import annotations

from aiogram.types import User as TgUser

from app.database.database import Database
from app.database.models import User
from app.database.repositories import UserRepo
from app.utils.cached_reads import CachedReads

CACHE_SECONDS = 60.0  # every message in a connected chat asks for its owner


class UserService:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._users: CachedReads[int, User] = CachedReads(self._read, limit=20_000, seconds=CACHE_SECONDS)

    async def _read(self, user_id: int) -> User | None:
        async with self.db.session() as s:
            return await UserRepo(s).get(user_id)

    async def register(self, tg_user: TgUser) -> tuple[User, bool]:
        async with self.db.session() as s:
            user, created = await UserRepo(s).upsert(
                telegram_id=tg_user.id,
                username=tg_user.username,
                first_name=tg_user.first_name,
                last_name=tg_user.last_name,
                language_code=tg_user.language_code,
            )
        self.forget(user.id)
        return user, created

    async def get(self, user_id: int) -> User | None:
        return await self._users.get(user_id)

    def forget(self, user_id: int) -> None:
        """The user was changed or deleted."""
        self._users.forget(user_id)

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        async with self.db.session() as s:
            return await UserRepo(s).get_by_telegram_id(telegram_id)
