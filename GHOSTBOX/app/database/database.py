"""Async engine and session management."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.database.models import Base

logger = logging.getLogger(__name__)


SQLITE_PRAGMAS = (
    "foreign_keys=ON",
    "journal_mode=WAL",  # readers and the writer do not wait for each other
    "synchronous=NORMAL",  # safe with WAL: the file cannot be damaged, and a crash of the bot loses nothing
    "busy_timeout=30000",
    f"journal_size_limit={16 * 2**20}",  # after a big clean-up the journal gives its space back
)


def read_json(text: str) -> Any:
    """A damaged value reads as None, and whoever asked for it falls back to the default."""
    try:
        return json.loads(text)
    except ValueError:
        logger.warning("a damaged JSON value in the database is ignored (%s characters)", len(text))
        return None


class Database:
    def __init__(self, url: str, echo: bool = False) -> None:
        self.url = url
        parsed = make_url(url)
        self.is_sqlite = parsed.get_backend_name() == "sqlite"
        in_a_file = self.is_sqlite and parsed.database and parsed.database != ":memory:"
        self.file = Path(str(parsed.database)) if in_a_file else None
        if self.file is not None:
            self.file.parent.mkdir(parents=True, exist_ok=True)

        # hide_parameters: an SQL error must not put names, ids or message texts into the log.
        kwargs: dict[str, object] = {
            "echo": echo,
            "pool_pre_ping": not self.is_sqlite,
            "hide_parameters": True,
            "json_deserializer": read_json,
        }
        if self.is_sqlite:
            kwargs["connect_args"] = {"timeout": 30}
        self.engine: AsyncEngine = create_async_engine(url, **kwargs)

        if self.is_sqlite:

            @event.listens_for(self.engine.sync_engine, "connect")
            def _sqlite_pragmas(dbapi_connection, _record) -> None:  # type: ignore[no-untyped-def]
                cursor = dbapi_connection.cursor()
                for pragma in SQLITE_PRAGMAS:
                    cursor.execute(f"PRAGMA {pragma}")
                cursor.close()

        self.sessionmaker = async_sessionmaker(self.engine, expire_on_commit=False, class_=AsyncSession)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Unit of work: commits on success, rolls back on any exception."""
        async with self.sessionmaker() as session:
            try:
                yield session
                await session.commit()
            except BaseException:
                await session.rollback()
                raise

    async def reusable_bytes(self) -> int:
        """Room inside the file of an SQLite database that deleted rows have left."""
        if not self.is_sqlite:
            return 0
        async with self.engine.connect() as connection:
            pages = (await connection.exec_driver_sql("PRAGMA freelist_count")).scalar_one()
            page_size = (await connection.exec_driver_sql("PRAGMA page_size")).scalar_one()
        return int(pages) * int(page_size)

    async def create_all(self) -> None:
        """Create tables directly (tests). Production uses Alembic migrations."""
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def dispose(self) -> None:
        await self.engine.dispose()
