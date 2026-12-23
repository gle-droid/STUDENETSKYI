"""/admin (owner only), media quota, disk guard, backups."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import DeleteMessage, SendDocument, SendMessage, SendPhoto
from sqlalchemy import select, update

from app.database.database import Database
from app.database.models import ActionLog, MediaFile, StoredMessage, User
from app.database.repositories import LogRepo
from app.integrations.ai_provider import AIQuotaExceeded
from app.services.maintenance import export_data, import_data
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.test_business import connect, owner_user_id
from tests.test_outage import Outage

SECRET_TEXT = "очень личное сообщение"


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"admin_ids": [OWNER_ID], "media_quota_mb": 1, "ai_daily_requests_per_user": 30, "ai_daily_requests_total": 500}


async def use_ai(app: App, user_id: int, requests: int = 1) -> None:
    for _ in range(requests):
        await app.services.ai._reserve(user_id, datetime.now(UTC).date(), own_key=False)


def buttons(message) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return {b.callback_data: b for row in message.reply_markup.inline_keyboard for b in row}


async def test_admin_screen_counts_people_and_stars(app: App) -> None:
    await connect(app)
    await app.partner.send("/start")
    await app.partner.pay("ghostbox_pro", total_amount=app.config.pro_price_stars)
    await app.partner.pay("donate_10", total_amount=10)
    await app.owner_in_business_chat().send(".help")
    for telegram_id, requests in ((OWNER_ID, 2), (PARTNER_ID, 1)):
        user = await app.services.users.get_by_telegram_id(telegram_id)
        await use_ai(app, user.id, requests)
    await app.owner.send("/admin")
    caption = app.env.calls.last(SendPhoto).caption
    assert "Люди: 2" in caption and "Подключили бота: 1" in caption
    assert "подарок: 1" in caption
    price = app.config.pro_price_stars
    assert f"Подписки: {price} / {price} / {price}" in caption
    assert "Пожертвования: 10 / 10 / 10" in caption
    assert ".help" in caption
    assert "Запросов: 3 / 500" in caption and "Людей: 2" in caption

    panel = app.owner_dm().messages[-1]
    await app.owner.click(buttons(panel)["n:admin_users"], message=panel)
    users = app.owner_dm().messages[-1].caption
    assert "Марина" in users and "👑 Pro" in users


async def test_who_was_active_and_which_commands_are_popular(app: App) -> None:
    log = [  # who, what, how it went, how many hours ago
        *[(1, "command.echo", "started", 1), (1, "command.echo", "ok", 1), (1, "command.spam", "refused", 2)],
        *[(2, "command.echo", "started", 30), (2, "command.ghost", "started", 40), (3, "command.ghost", "started", 100)],
        *[(3, "command.ghost", "started", 101), (4, "command.stalk", "started", 24 * 8), (5, "pro.trial", "ok", 1)],
    ]
    async with app.services.db.session() as s:
        s.add_all(User(id=number, telegram_id=10_000 + number) for number in range(1, 6))
        await s.flush()
        for user_id, action, status, hours in log:
            when = datetime.now(UTC) - timedelta(hours=hours)
            s.add(ActionLog(user_id=user_id, action=action, status=status, details={}, created_at=when))
    stats = await app.services.admin_stats.collect()
    assert (stats.active_day, stats.active_week) == (1, 3)
    assert stats.top == [("ghost", 3), ("echo", 2)]


async def test_admin_is_invisible_to_everyone_else(app: App) -> None:
    await app.owner.send("/start")
    menu = app.owner_dm().messages[-1]
    assert "n:admin" in buttons(menu)
    await app.partner.send("/start")
    partner_menu = app.env.chat(PARTNER_ID).messages[-1]
    assert "n:admin" not in buttons(partner_menu)
    await app.partner.send("/admin")
    for button in ("n:admin", "n:admin_users", "n:admin_backup", "n:admin_restore"):
        forged = buttons(menu)["n:admin"].model_copy(update={"callback_data": button})
        try:
            await app.partner.click(forged, message=partner_menu)
        except Exception as exc:  # the toolkit may refuse a button that is not in the message
            assert "button" in str(exc).lower()
    shown = [c.caption or "" for c in app.env.calls.all(SendPhoto) if c.chat_id == PARTNER_ID]
    texts = [c.text for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    assert not any("Люди:" in text for text in shown + texts)
    assert app.env.calls.count(SendDocument) == 0


async def add_media(app: App, user_id: int, number: int, size: int) -> int:
    path = app.config.media_dir / str(user_id) / f"{number}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    async with app.services.db.session() as s:
        message = StoredMessage(
            user_id=user_id, chat_id=5, message_id=number, text=f"m{number}", timestamp=datetime.now(UTC) + timedelta(seconds=number)
        )
        s.add(message)
        await s.flush()
        media = MediaFile(
            message_id=message.id,
            media_type="photo",
            file_id=f"f{number}",
            file_path=str(path.relative_to(app.config.storage_dir)),
            file_size=size,
            status="saved",
        )
        s.add(media)
        await s.flush()
        return media.id


async def test_media_quota_removes_only_the_oldest_files(app: App) -> None:
    await app.partner.send("/start")
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(PARTNER_ID)
    store = app.services.store
    quota = await store._quota_bytes(user.id)
    assert quota == 1024 * 1024
    assert await store._quota_bytes(await owner_user_id(app)) is None, "the bot's owner has no limit"
    ids = [await add_media(app, user.id, n, 400_000) for n in (1, 2, 3)]
    assert await store.enforce_quota(user.id, quota) == 1
    folder = app.config.media_dir / str(user.id)
    assert sorted(p.name for p in folder.iterdir()) == ["2.jpg", "3.jpg"]
    async with app.services.db.session() as s:
        rows = (await s.execute(select(MediaFile.id, MediaFile.status).order_by(MediaFile.id))).all()
        assert [tuple(r) for r in rows] == [(ids[0], "skipped"), (ids[1], "saved"), (ids[2], "saved")]
        assert len((await s.scalars(select(StoredMessage.text))).all()) == 3, "texts stay"


async def test_full_disk_stops_media_and_warns_once(app: App) -> None:
    await app.owner.send("/start")
    media_id = await add_media(app, await owner_user_id(app), 1, 10)
    async with app.services.db.session() as s:
        await s.execute(update(MediaFile).values(status="pending", file_path=None))
    app.services.store.disk.percent = lambda: 95.0
    assert await app.services.store.download(media_id) == "skipped"

    maintenance = app.services.maintenance
    level = 50.0
    maintenance.disk.percent = lambda: level  # type: ignore[method-assign]
    assert not await maintenance.check_disk()
    level = 85.0
    assert await maintenance.check_disk()
    assert "85%" in app.env.calls.last(SendMessage).text
    assert not await maintenance.check_disk(), "one warning, not one every ten minutes"
    level = 60.0
    await maintenance.check_disk()
    level = 81.0
    assert await maintenance.check_disk()


async def test_backup_has_no_messages_and_restores(app: App, new_database: Callable[[str], str]) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    await app.services.settings.set(user_id, "antidelete.enabled", True)
    await app.partner_in_business_chat().send(SECRET_TEXT)
    await app.partner.send("/start")
    await app.partner.pay("ghostbox_pro", total_amount=app.config.pro_price_stars)
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    until = await app.services.pro.until(partner.id)

    data, counts = await export_data(app.services.db)
    text = gzip.decompress(data).decode()
    assert SECRET_TEXT not in text and "api_key" not in text
    assert set(json.loads(text)["tables"]) == {"users", "user_settings", "business_connections", "gift_codes", "logs"}

    fresh = Database(new_database("restored"))
    try:
        await fresh.create_all()
        assert await import_data(fresh, data) == counts
        async with fresh.session() as s:
            assert set(await s.scalars(select(User.telegram_id))) == {OWNER_ID, PARTNER_ID}
        restored, _ = await export_data(fresh)
        assert json.loads(gzip.decompress(restored))["tables"] == json.loads(text)["tables"]
        assert str(until) in text
        with pytest.raises(ValueError, match="already has users"):
            await import_data(fresh, data)
    finally:
        await fresh.dispose()


async def test_backup_goes_only_to_the_admin_silently_and_replaces_the_old_one(app: App) -> None:
    await app.owner.send("/start")
    assert await app.services.maintenance.backup()
    first = app.owner_dm().messages[-1].message_id
    assert await app.services.maintenance.backup()
    sent = app.env.calls.all(SendDocument)
    assert {c.chat_id for c in sent} == {OWNER_ID} and all(c.disable_notification for c in sent)
    assert app.env.calls.last(DeleteMessage).message_id == first


async def test_backup_survives_a_short_outage_and_keeps_the_old_one_in_a_long_one(app: App) -> None:
    await app.owner.send("/start")
    maintenance = app.services.maintenance
    app.env.on(SendDocument).raises(TelegramNetworkError, "connection reset", times=1)
    assert await maintenance.backup()
    kept = app.owner_dm().messages[-1].message_id
    outage = Outage(app, "network", lambda method: isinstance(method, SendDocument))
    assert not await maintenance.backup()
    assert not app.env.calls.all(DeleteMessage), "the last good backup stays in the chat"
    outage.on = False
    assert await maintenance.backup()
    assert app.env.calls.last(DeleteMessage).message_id == kept


async def test_place_of_the_last_backup_is_never_half_written(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await app.owner.send("/start")
    maintenance = app.services.maintenance
    assert await maintenance.backup()
    good = maintenance._load_state()
    assert set(good) == {str(OWNER_ID)}
    with monkeypatch.context() as patched:

        def no_room(*_: object, **__: object) -> None:
            raise OSError(28, "No space left on device")

        patched.setattr("app.services.maintenance.os.replace", no_room)
        assert await maintenance.backup(), "the backup itself is sent"
    assert maintenance._load_state() == good
    for broken in ("", "{", "[]", '{"1001": "x"}', '{"1001": null}'):
        maintenance._state_file.write_text(broken)
        assert maintenance._load_state() == {}, broken
        assert await maintenance.backup(), broken


async def test_backup_made_while_people_come_and_go_can_be_restored(app: App, new_database: Callable[[str], str]) -> None:
    """The tables are read one after another, so a row may belong to a user who is not in the backup."""
    await connect(app)
    data, counts = await export_data(app.services.db)
    payload = json.loads(gzip.decompress(data))
    tables = payload["tables"]
    tables["user_settings"].append({**tables["user_settings"][0], "id": 900, "user_id": 555})
    payment = {
        "id": 901,
        "user_id": 555,
        "action": "pro.paid",
        "status": "ok",
        "created_at": payload["created_at"],
        "details": {"stars": 99},
    }
    tables["logs"].append({**dict.fromkeys(ActionLog.__table__.columns.keys()), **payment})

    fresh = Database(new_database("restored"))
    try:
        await fresh.create_all()
        restored = await import_data(fresh, gzip.compress(json.dumps(payload).encode()))
        assert restored["users"] == counts["users"] and restored["user_settings"] == counts["user_settings"]
        async with fresh.session() as s:
            row = await s.get(ActionLog, 901)
            assert row is not None and row.user_id is None and row.details == {"stars": 99}, "the income stays, without a name"
    finally:
        await fresh.dispose()


@pytest.mark.parametrize("damage", ["empty", "text", "cut", "other format", "list"])
async def test_a_damaged_backup_is_explained_and_changes_nothing(app: App, damage: str) -> None:
    await app.owner.send("/start")
    data, _ = await export_data(app.services.db)
    broken = {
        "empty": b"",
        "text": b"not a backup",
        "cut": data[: len(data) // 2],
        "other format": gzip.compress(b'{"format": 99, "tables": {}}'),
        "list": gzip.compress(b"[1, 2]"),
    }[damage]
    with pytest.raises(ValueError, match=r"not a GHOSTBOX backup|unknown backup format"):
        await import_data(app.services.db, broken)
    async with app.services.db.session() as s:
        assert list(await s.scalars(select(User.telegram_id))) == [OWNER_ID]


async def test_payments_survive_the_log_cleanup(app: App) -> None:
    await app.owner.send("/start")
    await app.owner.pay("donate_10", total_amount=10)
    async with app.services.db.session() as s:
        await LogRepo(s).purge_older_than(datetime.now(UTC) + timedelta(days=1))
        assert list(await s.scalars(select(ActionLog.action))) == ["donate.paid"]


async def test_pro_user_gets_30_ai_requests_a_day(app: App) -> None:
    await app.partner.send("/start")  # the trial gives Pro
    user = await app.services.users.get_by_telegram_id(PARTNER_ID)
    await use_ai(app, user.id, 30)
    with pytest.raises(AIQuotaExceeded):
        await use_ai(app, user.id)
    await app.services.settings.set(user.id, "pro.until", 0)  # the same person without Pro
    with pytest.raises(AIQuotaExceeded):
        await use_ai(app, user.id)
    assert (await app.services.ai.usage_today(user.id))[0] == 30
