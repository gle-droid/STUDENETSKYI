"""How long the copies of photos and videos stay on the disk. The messages themselves live as long as the person chose."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.database.models import MediaFile, StoredMessage
from tests.conftest import App
from tests.test_business import connect, owner_user_id


async def saved(app: App, kind: str, days: float, message_id: int = 1) -> tuple[int, str]:
    relative = f"media/1/7/{message_id}.bin"
    path = app.config.storage_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    user_id = await owner_user_id(app)
    async with app.services.db.session() as s:
        when = datetime.now(UTC) - timedelta(days=days)
        message = StoredMessage(
            user_id=user_id, chat_id=7, message_id=message_id, is_outgoing=False, message_type=kind, edit_history=[], timestamp=when
        )
        s.add(message)
        await s.flush()
        media = MediaFile(message_id=message.id, media_type=kind, file_id="f", file_unique_id="u", status="saved", file_path=relative)
        s.add(media)
        await s.flush()
        return media.id, relative


@pytest.mark.parametrize(
    ("kind", "days", "stays"),
    [
        ("video", 6.9, True),
        ("video", 7.1, False),
        ("video_note", 7.1, False),
        ("animation", 7.1, False),
        ("photo", 13.9, True),
        ("photo", 14.1, False),
        ("voice", 29, True),
        ("audio", 29, True),
        ("document", 29, True),
        ("sticker", 29, True),
    ],
)
async def test_the_age_of_a_copy(app: App, kind: str, days: float, stays: bool) -> None:
    await connect(app)
    media_id, relative = await saved(app, kind, days)
    stats = await app.services.retention.run()
    async with app.services.db.session() as s:
        media = await s.get(MediaFile, media_id)
        assert media is not None and media.file_id == "f", "Telegram can still send it again"
        assert (media.status, media.file_path) == (("saved", relative) if stays else ("skipped", None))
        assert await s.scalar(select(StoredMessage.id)) is not None, "the message stays"
    assert (app.config.storage_dir / relative).exists() is stays
    assert stats["media"] == (0 if stays else 1) and stats["messages"] == 0


async def test_many_old_copies_go_at_once(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.message_store.OLD_COPIES", 2)
    await connect(app)
    for number in range(1, 6):
        await saved(app, "video", 8, number)
    assert (await app.services.retention.run())["media"] == 5
    assert (await app.services.retention.run())["media"] == 0
