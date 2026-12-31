"""A disk that is filling up: what is still saved, who is told, and how everything starts again."""

from __future__ import annotations

from collections import namedtuple
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiogram.methods import SendMessage
from sqlalchemy import func, insert, select

from app.database.models import MediaFile, StoredMessage
from app.services.disk import Disk
from tests.conftest import OWNER_ID, App, sqlite_only
from tests.test_business import connect, owner_user_id

Usage = namedtuple("Usage", "total used free")
MB = 2**20


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"admin_ids": [OWNER_ID]}


async def count(app: App, text: str) -> int:
    async with app.services.db.session() as s:
        return await s.scalar(select(func.count(StoredMessage.id)).where(StoredMessage.text == text)) or 0


@sqlite_only
async def test_messages_are_saved_again_after_old_ones_are_removed(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    user_id = await owner_user_id(app)
    old = datetime.now(UTC) - timedelta(days=100)
    async with app.services.db.session() as s:
        rows = [
            {"user_id": user_id, "chat_id": 7, "message_id": n, "is_outgoing": False, "text": "старое " * 40, "timestamp": old}
            for n in range(5000)
        ]
        await s.execute(insert(StoredMessage), [{**row, "message_type": "text", "edit_history": []} for row in rows])

    maintenance, partner = app.services.maintenance, app.partner_in_business_chat()
    # The file of the database stays as big as it was, whatever is deleted.
    monkeypatch.setattr("app.services.disk.shutil.disk_usage", lambda _: Usage(20 * MB, 19.5 * MB, 0.5 * MB))
    assert await maintenance.check_disk()
    assert "не сохраняются" in app.env.calls.last(SendMessage).text and app.env.calls.last(SendMessage).chat_id == OWNER_ID
    await partner.send("не влезло")
    assert await count(app, "не влезло") == 0

    assert (await app.services.retention.run())["messages"] == 5000
    assert not await maintenance.check_disk(), "the room is inside the file now, nothing to warn about"
    assert maintenance.disk.percent() < 95
    await partner.send("влезло")
    assert await count(app, "влезло") == 1


async def test_the_admin_is_told_twice_at_most(app: App) -> None:
    await app.owner.send("/start")
    maintenance, level = app.services.maintenance, 0.0
    maintenance.disk.percent = lambda: level  # type: ignore[method-assign]

    async def told(percent: float) -> str | None:
        nonlocal level
        level = percent
        return app.env.calls.last(SendMessage).text if await maintenance.check_disk() else None

    assert await told(79) is None
    first = await told(85)
    assert first and "85%" in first and "На 90%" in first and "На 95%" in first
    assert await told(94) is None
    second = await told(96)
    assert second and "96%" in second and "больше не сохраняются" in second
    assert await told(97) is None and await told(90) is None, "already known"
    assert await told(60) is None
    assert await told(81), "freed and full again"


async def test_only_a_database_on_the_same_disk_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.disk.shutil.disk_usage", lambda _: Usage(100 * MB, 90 * MB, 10 * MB))

    class HalfEmpty:
        file: Path | None = tmp_path / "bot.db"

        async def reusable_bytes(self) -> int:
            return 50 * MB

    HalfEmpty.file.touch()
    elsewhere = SimpleNamespace(exists=lambda: True, stat=lambda: SimpleNamespace(st_dev=-1))
    for file, percent in ((HalfEmpty.file, 40), (elsewhere, 90), (None, 90), (tmp_path / "not created yet.db", 90)):
        db = HalfEmpty()
        db.file = file
        disk = Disk(tmp_path / "storage that is not created yet", db)  # type: ignore[arg-type]
        await disk.refresh()
        assert disk.percent() == percent, file


@pytest.mark.parametrize(
    ("kind", "megabytes", "goes_to_the_disk"),
    [
        ("video", 5, True),
        ("video", 6, False),
        ("video_note", 6, False),
        ("animation", 6, False),
        ("document", 6, True),
        ("video", None, True),
    ],
)
async def test_a_heavy_video_is_not_kept_on_the_disk_even_for_the_admin(
    app: App, monkeypatch: pytest.MonkeyPatch, kind: str, megabytes: int | None, goes_to_the_disk: bool
) -> None:
    """Telegram usually sends it again by its file_id."""
    await connect(app)
    owner_id = await owner_user_id(app)
    fetched: list[int] = []

    async def fetch(media_id: int, *_: object) -> tuple[str, None]:
        fetched.append(media_id)
        return "failed", None

    monkeypatch.setattr(app.services.store, "_fetch", fetch)
    async with app.services.db.session() as s:
        message = StoredMessage(
            user_id=owner_id, chat_id=7, message_id=1, is_outgoing=False, message_type=kind, edit_history=[],
            timestamp=datetime.now(UTC),
        )  # fmt: skip
        s.add(message)
        await s.flush()
        media = MediaFile(
            message_id=message.id, media_type=kind, file_id="f", file_unique_id="u", status="pending",
            file_size=megabytes and megabytes * MB,
        )  # fmt: skip
        s.add(media)
        await s.flush()
        media_id = media.id
    status = await app.services.store.download(media_id)
    assert bool(fetched) is goes_to_the_disk and (status == "skipped") is not goes_to_the_disk
