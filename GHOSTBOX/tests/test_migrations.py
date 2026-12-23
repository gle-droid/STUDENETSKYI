"""Alembic: an old database becomes exactly what the code expects, nothing in it is lost on the way, and problems are explained."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import MetaData, Table
from sqlalchemy.engine import make_url

from app.config import Settings
from app.database.database import Database
from app.main import alembic_config, run_migrations
from tests.conftest import OWNER_ID, PARTNER_ID, sqlite_only

NOW = datetime(2026, 12, 20, 12, 30)
REVISIONS = [script.revision for script in reversed(list(ScriptDirectory("migrations").walk_revisions()))]
ROWS: dict[str, dict[str, Any]] = {  # a row of every table of the first version
    "users": {"id": 7, "telegram_id": OWNER_ID, "first_name": "Олег", "is_blocked": False},
    "user_settings": {"id": 1, "user_id": 7, "setting_key": "pro.until", "setting_value": 1_900_000_000},
    "business_connections": {
        **{"id": 1, "user_id": 7, "connection_id": "bc", "user_chat_id": OWNER_ID, "is_enabled": True},
        **{"permissions": {"can_reply": True}},
    },
    "chats": {"id": 1, "user_id": 7, "chat_id": PARTNER_ID, "chat_title": "Марина", "chat_type": "private", "is_allowed": True},
    "chat_settings": {
        **{"id": 1, "user_id": 7, "chat_id": PARTNER_ID, "feature": "ban", "is_enabled": True},
        **{"configuration": {"words": ["казино"]}},
    },
    "messages": {
        **{"id": 5, "user_id": 7, "chat_id": PARTNER_ID, "message_id": 40, "message_type": "photo", "text": "привет 🤡"},
        **{"is_outgoing": False, "timestamp": NOW, "deleted_at": NOW, "edit_history": [{"text": "прив", "replaced_at": "2026"}]},
    },
    "media_files": {"id": 1, "message_id": 5, "media_type": "photo", "file_id": "f", "status": "saved", "file_size": 2**33},
    "active_tasks": {
        **{"id": 1, "user_id": 7, "chat_id": PARTNER_ID, "task_type": "print", "status": "running"},
        **{"configuration": {"until": "2030"}},
    },
    "moderation": {"id": 1, "chat_id": -100500, "target_user_id": 3, "status": "active", "attempts": 0},
    "group_members": {"id": 1, "chat_id": -100500, "user_id": 3, "username": "petya"},
    "ai_settings": {"id": 1, "user_id": 7, "provider": "gemini"},
    "ai_usage": {"id": 1, "user_id": 7, "day": date(2026, 12, 20), "requests": 3, "input_tokens": 10, "output_tokens": 20},
    "logs": {"id": 1, "user_id": 7, "action": "pro.paid", "status": "ok", "details": {"stars": 99, "tx": "t"}},
}


async def migrate(config: Settings, revision: str) -> None:
    """Alembic runs an event loop of its own."""
    step = command.downgrade if revision.startswith("-") else command.upgrade
    await asyncio.to_thread(step, alembic_config(config), revision)


async def tables(db: Database) -> dict[str, Table]:
    metadata = MetaData()
    async with db.engine.connect() as connection:
        await connection.run_sync(metadata.reflect)
    return dict(metadata.tables)


async def check_rows(db: Database) -> None:
    found = await tables(db)
    async with db.engine.connect() as connection:
        for name, row in ROWS.items():
            stored = (await connection.execute(found[name].select())).mappings().one()
            plain = {k: v.replace(tzinfo=None) if isinstance(v, datetime) else v for k, v in stored.items() if k in row}
            assert plain == row, name


async def test_an_empty_database_gets_what_the_models_describe(config: Settings) -> None:
    await migrate(config, "head")
    await asyncio.to_thread(command.check, alembic_config(config))  # raises when a table, a column or an index differs
    await migrate(config, "head")  # the next start has nothing to do


async def test_data_survives_every_step_up_and_down(config: Settings) -> None:
    db = Database(config.database_url)
    await migrate(config, REVISIONS[0])
    old = await tables(db)
    assert set(old) - {"alembic_version"} == set(ROWS), "a row of every table takes part"
    async with db.engine.begin() as connection:
        for name, row in ROWS.items():
            times = {column.name: NOW for column in old[name].columns if column.name.endswith("_at")}
            await connection.execute(old[name].insert().values({**times, **row}))
    for revision in REVISIONS[1:]:
        await migrate(config, revision)
        await check_rows(db)
    for _ in REVISIONS[1:]:
        await migrate(config, "-1")
        await check_rows(db)
    await migrate(config, "head")
    await check_rows(db)
    await asyncio.to_thread(command.check, alembic_config(config))
    await db.dispose()


@sqlite_only
@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")  # aiosqlite reports a failed opening twice
@pytest.mark.parametrize("damage", ["garbage", "pages", "cut", "newer", "folder"])
def test_an_unusable_database_is_explained_and_left_alone(config: Settings, damage: str) -> None:
    run_migrations(config)
    file = Path(str(make_url(config.database_url).database))
    content = file.read_bytes()
    if damage == "garbage":
        file.write_bytes(b"this is not a database" * 500)
    elif damage == "pages":
        file.write_bytes(content[:4096] + b"\xaa" * (len(content) - 4096))
    elif damage == "cut":
        file.write_bytes(content[:20_000])
    elif damage == "newer":
        with closing(sqlite3.connect(file)) as db, db:
            db.execute("update alembic_version set version_num = '9999'")
    else:
        file.unlink()
        file.mkdir()
    before = file.read_bytes() if file.is_file() else None
    with pytest.raises(SystemExit) as stopped:
        run_migrations(config)
    for thread in threading.enumerate():
        if "_connection_worker_thread" in thread.name:
            thread.join(5)  # or its second report lands in another test
    expected = {"newer": "made by a newer version", "folder": "cannot be opened"}.get(damage, "is damaged")
    assert expected in str(stopped.value)
    assert (file.read_bytes() if file.is_file() else None) == before
