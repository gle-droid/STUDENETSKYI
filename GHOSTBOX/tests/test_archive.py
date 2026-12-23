"""Archives: complete, in order, within Telegram's limit, safe to open, and never on the disk longer than needed."""

from __future__ import annotations

import asyncio
import base64
import re
import shutil
from collections import namedtuple
from collections.abc import Iterable
from contextlib import aclosing
from datetime import UTC, datetime, timedelta

import pytest
from aiogram.exceptions import TelegramEntityTooLarge, TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import SendDocument

from app.database.models import Chat, MediaFile, StoredMessage
from app.i18n import t
from app.services import archive_service
from app.services.archive_service import ArchiveError, ArchivePart, ArchiveRequest
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.crawler import press
from tests.test_business import connect, dm_texts, owner_user_id

START = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)
TEXT = re.compile(r'<div class="text">(.*?)</div>')
MB = 1024 * 1024


async def fill(app: App, count: int, **values: object) -> int:
    """`count` stored messages «сообщение 1…», two of them in every minute."""
    await connect(app)
    user_id = await owner_user_id(app)
    async with app.services.db.session() as s:
        s.add(Chat(user_id=user_id, chat_id=PARTNER_ID, chat_title="Марина & <Ко>", chat_type="private", business_connection_id="bc-ghost"))
        for number in range(1, count + 1):
            row = {"text": f"сообщение {number}", "timestamp": START + timedelta(minutes=number // 2), "is_outgoing": number % 2 == 0}
            s.add(StoredMessage(user_id=user_id, chat_id=PARTNER_ID, message_id=number, edit_history=[], **{**row, **values}))
    return user_id


async def add_media(app: App, user_id: int, message_id: int, content: bytes | None, kind: str = "photo", **values: object) -> None:
    from sqlalchemy import select

    path = app.config.media_dir / str(user_id) / f"{message_id}.jpg"
    if content is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    async with app.services.db.session() as s:
        row = await s.scalar(select(StoredMessage).where(StoredMessage.user_id == user_id, StoredMessage.message_id == message_id))
        assert row is not None
        media = {"file_path": path.relative_to(app.config.storage_dir).as_posix(), "status": "saved", "file_size": len(content or b"")}
        s.add(MediaFile(message_id=row.id, media_type=kind, file_id="x", **{**media, **values}))


def request(user_id: int, **values: object) -> ArchiveRequest:
    base = {"since": None, "until": None, "include_media": True, "lang": "ru", "tz": "Europe/Kyiv"}
    return ArchiveRequest(user_id=user_id, owner_telegram_id=OWNER_ID, chat_id=PARTNER_ID, **{**base, **values})  # type: ignore[arg-type]


async def build(app: App, wanted: ArchiveRequest) -> tuple[list[ArchivePart], list[str]]:
    parts, pages = [], []
    async with aclosing(app.services.archive.parts(wanted)) as files:
        async for part in files:
            parts.append(part)
            pages.append(part.path.read_text(encoding="utf-8"))
            assert part.size == part.path.stat().st_size <= app.config.upload_limit_bytes
    assert left_on_disk(app) == []
    return parts, pages


def left_on_disk(app: App) -> list[str]:
    return [path.name for path in app.config.tmp_dir.rglob("*")] if app.config.tmp_dir.exists() else []


def texts(pages: Iterable[str]) -> list[str]:
    return [text for page in pages for text in TEXT.findall(page)]


async def test_a_short_conversation_is_one_file(app: App) -> None:
    user_id = await fill(app, 3)
    (part,), (page,) = await build(app, request(user_id))
    assert (part.number, part.filename, part.messages, part.media, part.missing) == (0, f"chat_{PARTNER_ID}.html", 3, 0, 0)
    assert texts([page]) == ["сообщение 1", "сообщение 2", "сообщение 3"]
    assert "01.03.2026 — 01.03.2026" in page and "часть" not in page
    assert page.count('<div class="day">') == 1 and "1 марта 2026" in page
    assert page.rstrip().endswith("</html>")


async def test_a_long_conversation_is_complete_and_in_order(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """More messages than fit into one page of the database and one file: none is lost, none is repeated."""
    monkeypatch.setattr(archive_service, "PAGE", 7)
    monkeypatch.setattr(archive_service, "MAX_PART_MESSAGES", 20)
    user_id = await fill(app, 65)
    parts, pages = await build(app, request(user_id))
    assert texts(pages) == [f"сообщение {number}" for number in range(1, 66)]
    assert [part.messages for part in parts] == [20, 20, 20, 5]
    assert [part.number for part in parts] == [1, 2, 3, 4]
    assert [part.filename for part in parts] == [f"chat_{PARTNER_ID}_{number}.html" for number in range(1, 5)]
    assert all(f"· часть {number}" in page for number, page in enumerate(pages, 1))
    assert all(page.count('<div class="day">') == 1 for page in pages), "each file begins with its date"


async def test_the_newest_messages_are_never_dropped(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """There used to be a silent limit that kept only the oldest messages."""
    monkeypatch.setattr(archive_service, "MAX_PART_MESSAGES", 400)
    user_id = await fill(app, 1203)
    _, pages = await build(app, request(user_id))
    assert texts(pages)[-1] == "сообщение 1203" and len(texts(pages)) == 1203


@pytest.fixture
def small_files(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.config.Settings.upload_limit_bytes", property(lambda self: MB))


async def test_photos_are_divided_between_files_of_the_allowed_size(app: App, small_files: None) -> None:
    user_id = await fill(app, 8)
    photos = {number: bytes([number]) * (300_000 + number) for number in range(1, 9)}
    for number, content in photos.items():
        await add_media(app, user_id, number, content)
    parts, pages = await build(app, request(user_id))
    assert len(parts) == 4 and sum(part.media for part in parts) == 8 and not sum(part.missing for part in parts)
    found = re.findall(r'<img src="data:image/jpeg;base64,([^"]+)" alt="фото">', "".join(pages))
    assert [base64.b64decode(data, validate=True) for data in found] == list(photos.values()), "every photo is whole"
    assert texts(pages) == [f"сообщение {number}" for number in range(1, 9)]


async def test_what_cannot_be_shown_is_marked_and_the_rest_is_there(app: App, small_files: None) -> None:
    user_id = await fill(app, 7)
    await add_media(app, user_id, 1, b"x" * MB)  # more than a whole file may be
    await add_media(app, user_id, 2, None)  # gone from the disk
    await add_media(app, user_id, 3, None, status="pending", file_path=None)
    await add_media(app, user_id, 4, None, status="too_large", file_path=None)
    await add_media(app, user_id, 5, b"x", file_path="../../../etc/passwd")  # a damaged record: outside of the storage
    await add_media(app, user_id, 6, b"", kind="sticker")
    (part,), (page,) = await build(app, request(user_id))
    assert (part.messages, part.media, part.missing) == (7, 1, 5)
    for reason in ("не поместилось по размеру", "не удалось сохранить", "ещё не скачано", "файл больше лимита загрузки"):
        assert reason in page
    assert "root:" not in page and len(texts([page])) == 7


async def test_unreadable_file_does_not_break_the_archive(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = await fill(app, 2)
    await add_media(app, user_id, 1, b"secret")
    monkeypatch.setattr(app.services.store, "absolute", lambda relative: app.config.media_dir)  # a folder instead of a file
    (part,), (page,) = await build(app, request(user_id))
    assert part.missing == 1 and "не удалось сохранить" in page


async def test_period_and_media_choice(app: App) -> None:
    user_id = await fill(app, 10)
    await add_media(app, user_id, 4, b"photo")
    wanted = request(user_id, since=START + timedelta(minutes=2), until=START + timedelta(minutes=3), include_media=False)
    (part,), (page,) = await build(app, wanted)
    assert texts([page]) == [f"сообщение {number}" for number in (4, 5, 6, 7)]
    assert "медиа не включены в архив" in page and "base64" not in page and part.missing == 0


async def test_answer_shows_the_beginning_of_the_message_it_answers(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive_service, "PAGE", 2)
    user_id = await fill(app, 4, text="длинный " * 40)
    async with app.services.db.session() as s:
        s.add(
            StoredMessage(
                user_id=user_id,
                chat_id=PARTNER_ID,
                message_id=5,
                text="ага",
                reply_to_message_id=1,
                timestamp=START + timedelta(days=1),
                edit_history=[],
            )
        )
        s.add(
            StoredMessage(
                user_id=user_id,
                chat_id=PARTNER_ID,
                message_id=6,
                text="нет",
                reply_to_message_id=404,
                timestamp=START + timedelta(days=1),
                edit_history=[],
            )
        )
    _, (page,) = await build(app, request(user_id))
    (reply,) = re.findall(r'<div class="reply">(.*?)</div>', page, re.S)
    assert reply == ("длинный " * 40)[:120]


async def test_nothing_in_the_conversation_becomes_code(app: App) -> None:
    evil = "<script>alert(1)</script><img src=x onerror=alert(1)>{{ 7*7 }}@@"
    user_id = await fill(app, 1, text=evil)
    await add_media(app, user_id, 1, b"x", kind="document", file_name='a" onclick="alert(1).html')
    _, (page,) = await build(app, request(user_id))
    assert "<script" not in page and "<img" not in page and "49" not in TEXT.findall(page)[0]
    assert "&lt;script&gt;alert(1)" in page and "Марина &amp; &lt;Ко&gt;" in page
    assert not re.search(r'<[^>]*" onclick="', page), "a file name cannot leave its attribute"
    policy = re.search(r'Content-Security-Policy" content="([^"]+)"', page)
    assert policy and policy[1].startswith("default-src 'none'") and "script" not in policy[1] and "http" not in policy[1]


async def test_another_user_gets_nothing(app: App) -> None:
    await fill(app, 3)
    await app.partner.send("/start")
    stranger = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert stranger is not None
    with pytest.raises(ArchiveError) as error:
        await build(app, request(stranger.id))
    assert error.value.key == "antichat.empty"
    with pytest.raises(ArchiveError):
        await build(app, request(stranger.id, only_ids=(1, 2, 3)))
    chat, count, _ = await app.services.business.chat_overview(stranger.id, PARTNER_ID)
    assert chat is None and count == 0


async def test_one_archive_at_a_time_for_a_user(app: App) -> None:
    user_id = await fill(app, 3)
    first = app.services.archive.parts(request(user_id))
    await anext(first)
    assert app.services.archive.is_busy(user_id)
    with pytest.raises(ArchiveError) as error:
        await build(app, request(user_id))
    assert error.value.key == "antichat.busy"
    waiting = asyncio.create_task(anext(app.services.archive.parts(request(user_id), wait=True)))
    await asyncio.sleep(0.05)
    assert not waiting.done()
    await first.aclose()
    assert (await asyncio.wait_for(waiting, 2)).messages == 3


async def test_nothing_stays_on_the_disk_when_the_reader_gives_up(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive_service, "MAX_PART_MESSAGES", 2)
    user_id = await fill(app, 9)
    with pytest.raises(ZeroDivisionError):
        async with aclosing(app.services.archive.parts(request(user_id))) as parts:
            async for part in parts:
                assert len([name for name in left_on_disk(app) if name.endswith(".html")]) == 1, "one file at a time"
                if part.number == 2:
                    raise ZeroDivisionError
    assert left_on_disk(app) == [] and not app.services.archive.is_busy(user_id)


async def ask_for_archive(app: App) -> str:
    await app.owner.send("/menu")
    menu = app.owner_dm().messages[-1]
    await press(app, OWNER_ID, menu, f"ar:build:{PARTNER_ID}:all:1")
    return next(m.caption or "" for m in reversed(app.owner_dm().messages) if m.photo)


async def test_archive_goes_to_the_dm_of_the_owner_only(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive_service, "MAX_PART_MESSAGES", 4)
    await fill(app, 6)
    menu = await ask_for_archive(app)
    calls = app.env.calls.all(SendDocument)
    assert [call.chat_id for call in calls] == [OWNER_ID, OWNER_ID]
    assert [call.document.filename for call in calls] == [f"chat_{PARTNER_ID}_1.html", f"chat_{PARTNER_ID}_2.html"]
    assert "часть 1. Сообщений: 4" in calls[0].caption and "часть 2. Сообщений: 2" in calls[1].caption
    assert "Марина &amp; &lt;Ко&gt;" in calls[0].caption
    assert "Архив чата" in menu and "Собираю" not in menu


@pytest.mark.parametrize("error", [TelegramNetworkError, TelegramForbiddenError, TelegramEntityTooLarge, "flood"])
async def test_the_user_learns_that_the_file_was_not_accepted(app: App, error: object) -> None:
    await fill(app, 3)
    if error == "flood":
        error = TelegramRetryAfter(method=SendDocument(chat_id=1, document="x"), message="Too Many Requests", retry_after=9999)
        handle = app.env.on(SendDocument).raises(error)
    else:
        handle = app.env.on(SendDocument).raises(error, "Request timeout error")
    with handle:
        menu = await ask_for_archive(app)
    assert t("ru", "antichat.send_failed") in menu and "Собираю" not in menu
    assert left_on_disk(app) == []


async def test_a_full_disk_is_explained(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await fill(app, 3)
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(100 * MB, 90 * MB, 10 * MB))
    menu = await ask_for_archive(app)
    assert t("ru", "antichat.no_space") in menu and not app.env.calls.count(SendDocument)
    assert left_on_disk(app) == []


async def test_leftovers_of_a_crash_are_removed(app: App) -> None:
    folder = app.config.tmp_dir / "archive-old"
    folder.mkdir(parents=True)
    (folder / "1.html").write_text("x")
    assert await app.services.archive.purge_tmp() == 0, "a file that may still be in use"
    assert await app.services.archive.purge_tmp(timedelta(0)) == 1
    assert left_on_disk(app) == []


async def test_chat_choice_shows_titles_as_they_are(app: App) -> None:
    await fill(app, 2)
    await app.owner.send(".antichat")
    buttons = [b.text for row in app.owner_dm().messages[-1].reply_markup.inline_keyboard for b in row]
    assert "Марина & <Ко> · 2" in buttons, buttons
    assert dm_texts(app)
