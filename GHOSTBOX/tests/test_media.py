"""Photos and other files of saved messages: broken downloads, full stops, deletions half way, files that belong to nobody."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiohttp
import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import GetFile
from aiogram.types import File
from sqlalchemy import select
from yarl import URL

from app.database.models import MediaFile
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.test_antidelete import antidelete, attach_photo, partner_writes  # noqa: F401  (fixture)
from tests.test_business import owner_user_id
from tests.test_outage import Outage

CONTENT = bytes(range(256)) * 1000


@pytest.fixture
async def photo(antidelete: App) -> int:  # noqa: F811
    """A photo of the partner that is waiting for its download."""
    antidelete.env.world.files["photo-id"] = CONTENT
    ids = await partner_writes(antidelete, "фото")
    return await attach_photo(antidelete, ids[0])


async def media(app: App, media_id: int) -> MediaFile:
    async with app.services.db.session() as s:
        row = await s.scalar(select(MediaFile).where(MediaFile.id == media_id))
        assert row is not None
        return row


def on_disk(app: App) -> list[Path]:
    return [path for path in app.config.media_dir.rglob("*") if path.is_file()]


def breaks(app: App, monkeypatch: pytest.MonkeyPatch, times: int, error: Exception) -> list[int]:
    """The first `times` downloads end in the middle. Returns a list that grows with every attempt."""
    attempts: list[int] = []

    async def stream(*_: object, **__: object) -> AsyncIterator[bytes]:
        attempts.append(1)
        yield CONTENT[:1000]
        if len(attempts) <= times:
            raise error
        yield CONTENT[1000:]

    monkeypatch.setattr(app.env.bot.session, "stream_content", stream)
    return attempts


async def test_a_broken_download_starts_over(antidelete: App, photo: int, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    attempts = breaks(antidelete, monkeypatch, 2, aiohttp.ClientPayloadError("not all bytes"))
    assert await antidelete.services.store.download(photo) == "saved"
    row = await media(antidelete, photo)
    assert len(attempts) == 3 and row.file_size == len(CONTENT)
    assert (antidelete.config.storage_dir / str(row.file_path)).read_bytes() == CONTENT


async def test_a_file_telegram_does_not_give_now_is_asked_for_later(antidelete: App, photo: int) -> None:  # noqa: F811
    store = antidelete.services.store
    outage = Outage(antidelete, "network", lambda method: isinstance(method, GetFile))
    assert await store.download(photo) == "pending"
    assert not on_disk(antidelete)
    outage.on = False
    store.start_workers()
    await antidelete.services.retention.run()
    async with asyncio.timeout(3):
        await store._queue.join()
    assert (await media(antidelete, photo)).status == "saved"


async def test_after_a_day_a_file_is_given_up(antidelete: App, photo: int) -> None:  # noqa: F811
    async with antidelete.services.db.session() as s:
        row = await s.get(MediaFile, photo)
        assert row is not None
        row.created_at = datetime.now(UTC) - timedelta(days=2)
    assert await antidelete.services.store.requeue_pending() == 0
    assert (await media(antidelete, photo)).status == "failed"


async def test_big_files_are_marked_and_not_downloaded(antidelete: App, photo: int) -> None:  # noqa: F811
    limit = antidelete.config.download_limit_bytes
    big = File(file_id="photo-id", file_unique_id="u", file_size=limit + 1, file_path="photo-id")
    with antidelete.env.on(GetFile).returns(big):
        assert await antidelete.services.store.download(photo) == "too_large"
    async with antidelete.services.db.session() as s:
        row = await s.get(MediaFile, photo)
        assert row is not None
        row.status = "pending"
    antidelete.env.on(GetFile).raises(TelegramBadRequest, "Bad Request: file is too big")
    assert await antidelete.services.store.download(photo) == "too_large"
    assert not on_disk(antidelete)


async def test_the_token_does_not_get_into_the_log(
    antidelete: App,  # noqa: F811
    photo: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The address of a file contains the token, and aiohttp puts the address into the text of its error."""
    token = antidelete.config.bot_token.get_secret_value()
    url = URL(f"https://api.telegram.org/file/bot{token}/photos/1.jpg")
    request = aiohttp.RequestInfo(url, "GET", headers={}, real_url=url)  # type: ignore[arg-type]
    error = aiohttp.ClientResponseError(request, (), status=404, message="Not Found")
    assert token in str(error)
    breaks(antidelete, monkeypatch, 99, error)
    with caplog.at_level(logging.DEBUG):
        assert await antidelete.services.store.download(photo) == "pending"
    assert "ClientResponseError" in caplog.text and token not in caplog.text


@pytest.mark.parametrize("chat_id", [None, PARTNER_ID, "too old"])
async def test_deleting_the_archive_during_a_download_leaves_no_file(
    antidelete: App,  # noqa: F811
    photo: int,
    monkeypatch: pytest.MonkeyPatch,
    chat_id: int | str | None,
) -> None:
    started, go_on = asyncio.Event(), asyncio.Event()

    async def stream(*_: object, **__: object) -> AsyncIterator[bytes]:
        yield CONTENT[:1000]
        started.set()
        await go_on.wait()
        yield CONTENT[1000:]

    monkeypatch.setattr(antidelete.env.bot.session, "stream_content", stream)
    download = asyncio.create_task(antidelete.services.store.download(photo))
    await started.wait()
    user_id = await owner_user_id(antidelete)
    if isinstance(chat_id, str):
        assert await antidelete.services.store.purge_expired(user_id, datetime.now(UTC) + timedelta(minutes=1)) == 1
    else:
        await antidelete.services.privacy.clear_archive(user_id, chat_id)
    go_on.set()
    assert await download == "missing"
    assert not on_disk(antidelete)


async def test_only_files_that_belong_to_nobody_are_removed(antidelete: App, photo: int) -> None:  # noqa: F811
    store = antidelete.services.store
    assert await store.download(photo) == "saved"
    known = on_disk(antidelete)[0]
    long_ago = time.time() - 7200
    lost = [known.with_name("99_lost.jpg"), antidelete.config.media_dir / "777" / "5" / "1_x.jpg"]
    for path in [*lost, known.with_name("100_new.jpg")]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    for path in [*lost, known]:
        os.utime(path, (long_ago, long_ago))
    assert (await antidelete.services.retention.run())["orphans"] == 2
    assert sorted(path.name for path in on_disk(antidelete)) == sorted([known.name, "100_new.jpg"])


async def test_clearing_one_chat_keeps_the_files_of_the_others(antidelete: App, photo: int) -> None:  # noqa: F811
    store = antidelete.services.store
    assert await store.download(photo) == "saved"
    other = store.chat_media_dir(await owner_user_id(antidelete), 555) / "1_x.jpg"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"x")
    assert await antidelete.services.privacy.clear_archive(await owner_user_id(antidelete), PARTNER_ID) == 1
    assert on_disk(antidelete) == [other]
    assert OWNER_ID not in {int(p.name) for p in antidelete.config.media_dir.iterdir()}, "folders are named by our own user ids"
