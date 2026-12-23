"""The hourly clean-up: everybody's messages live as long as that person chose, and nothing is kept for longer than it is needed."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import event, select

from app.database.models import ActionLog, GroupMember, Moderation, StoredMessage, User, UserSetting
from tests.conftest import GROUP_ID, MEMBER_ID, OWNER_ID, PARTNER_ID, App


def ago(days: float) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


async def save(app: App, *rows: object) -> None:
    async with app.services.db.session() as s:
        s.add_all(rows)


async def left(app: App, column) -> list:  # type: ignore[no-untyped-def,type-arg]
    async with app.services.db.session() as s:
        return sorted((await s.scalars(select(column))).all())


async def test_messages_live_as_long_as_their_owner_chose(app: App) -> None:
    await app.owner.send("/start")
    await app.partner.send("/start")
    users = app.services.users
    short, usual = [(await users.get_by_telegram_id(person)).id for person in (OWNER_ID, PARTNER_ID)]
    await app.services.settings.set(short, "storage.retention_days", 7)
    for owner, days in ((short, 6), (short, 8), (usual, 8), (usual, 29), (usual, 31)):
        await save(app, StoredMessage(user_id=owner, chat_id=5, message_id=days, text=f"{owner}: {days}", timestamp=ago(days)))

    assert (await app.services.retention.run())["messages"] == 2
    assert await left(app, StoredMessage.text) == sorted([f"{short}: 6", f"{usual}: 8", f"{usual}: 29"])


async def test_a_damaged_period_does_not_stop_the_clean_up(app: App) -> None:
    for person, days in ((OWNER_ID, "много"), (PARTNER_ID, 10**9)):
        await app.env.user(person).in_(person).send("/start")
        user = await app.services.users.get_by_telegram_id(person)
        await save(
            app,
            UserSetting(user_id=user.id, setting_key="storage.retention_days", setting_value=days),
            StoredMessage(user_id=user.id, chat_id=5, message_id=1, text="старое", timestamp=ago(31)),
            StoredMessage(user_id=user.id, chat_id=5, message_id=2, text="свежее", timestamp=ago(29)),
        )
    assert (await app.services.retention.run())["messages"] == 2
    assert await left(app, StoredMessage.text) == ["свежее", "свежее"]


async def test_people_without_old_messages_cost_nothing(app: App) -> None:
    """The job runs every hour for everybody, so it must not ask the database about each person."""
    statements: list[str] = []
    event.listen(app.services.db.engine.sync_engine, "before_cursor_execute", lambda *args: statements.append(args[2]))
    needed = []
    for people in (range(1), range(1, 30)):
        await save(app, *(User(id=100 + n, telegram_id=70_000 + n) for n in people))
        await save(app, *(StoredMessage(user_id=100 + n, chat_id=5, message_id=1, text="свежее", timestamp=ago(1)) for n in people))
        statements.clear()
        await app.services.retention.run()
        needed.append(len(statements))
    assert needed[0] == needed[1] < 15


async def test_finished_mutes_and_silent_members_are_forgotten(app: App) -> None:
    def mute(name: str, status: str, started: float, lifted: float | None) -> Moderation:
        times = {"started_at": ago(started), "lifted_at": None if lifted is None else ago(lifted)}
        return Moderation(chat_id=GROUP_ID, target_user_id=MEMBER_ID, target_name=name, status=status, **times)

    await save(
        app,
        mute("forever", "active", 400, None),
        mute("over long ago", "expired", 400, 91),
        mute("replaced long ago", "replaced", 400, 91),
        mute("just over", "lifted", 400, 1),
        GroupMember(chat_id=GROUP_ID, user_id=1, username="silent", updated_at=ago(91)),
        GroupMember(chat_id=GROUP_ID, user_id=2, username="talking", updated_at=ago(80)),
    )
    done = await app.services.retention.run()
    assert (done["mutes"], done["members"]) == (2, 1)
    assert await left(app, Moderation.target_name) == ["forever", "just over"]
    assert await left(app, GroupMember.username) == ["talking"]


async def test_the_log_is_cut_but_payments_stay(app: App) -> None:
    for action, days in (("command.echo", 91), ("command.echo", 80), ("pro.paid", 800), ("donate.paid", 800), ("gift.created", 800)):
        await save(app, ActionLog(action=action, status="ok", details={}, created_at=ago(days)))
    assert (await app.services.retention.run())["logs"] == 1
    assert await left(app, ActionLog.action) == ["command.echo", "donate.paid", "gift.created", "pro.paid"]
