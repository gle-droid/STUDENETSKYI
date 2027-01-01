"""The bot is stopped and started again: what must go on, what must not, and what people are told."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta

import pytest
from aiogram.methods import DeleteBusinessMessages, RestrictChatMember, SendChatAction, SendMessage
from sqlalchemy import select, update

from app.database.models import ActiveTask, MediaFile, Moderation, StoredMessage
from app.database.repositories import TaskRepo
from app.services.audit import AuditLog
from app.services.chat_modes import ANTIMAT, BAN, ECHO, GHOST, MEME, ROAST, SOKRAT, STALK, VANISH
from app.services.notify import TaskTarget
from app.services.settings_service import Prefs
from tests.conftest import CONNECTION_ID, GROUP_ID, MEMBER_ID, OWNER_ID, PARTNER_ID, App, until
from tests.screens import buttons_of, last_menu
from tests.test_antidelete import attach_photo
from tests.test_business import connect, dm_texts, owner_user_id

VALUES = {  # a value different from the default for every setting
    "lang": "en", "timezone": "Asia/Almaty", "notifications": False, "storage.enabled": True, "storage.media": False,
    "storage.retention_days": 7, "antidelete.enabled": True, "antidelete.edits": False, "antidelete.own": True,
    "antidelete.caught": 3, "antidelete.chats": ["7"],
    "business.chat_mode": "whitelist", "business.delete_commands": False, "ai.profanity": False, "bull.min": 1, "bull.max": 6,
    "bull.custom": ["своя фраза"], "sound.custom": ["имя\tfile-id"], "spam.interval": 2.5, "print.minutes": 30,
    "commands.disabled": ["echo"], "auto": {"on": True, "rules": [["цена, прайс", "1500"]]},
    "afk": {"since": 5, "until": 6, "reason": "сплю", "chats": {"7": ["Марина", 2, True]}},
    "pro.until": 2_000_000_000, "pro.trial_used": True, "pro.reminded_soon": 5, "pro.reminded_end": 6, "promo.told": "2027-01-01",
    "promo.last_call": "2027-01-01", "promo.invited": "2027-01-01",
    "promo.off": True, "ref.by": 3, "ref.rewarded": True,
    "ref.count": 4, "ref.days": 8, "start.pending": "ref_7", "recap.weekly": False, "recap.told": "2027-01-03",
    "code.used": ["GHOST"], "ui.simple": True, "ui.simple_offered": True,
}  # fmt: skip


async def test_every_setting_survives_a_restart(app: App) -> None:
    await app.owner.send("/start")
    user_id = await owner_user_id(app)
    settings = app.services.settings
    assert set(VALUES) == set(settings.schema), "a new setting must be added to this test"
    defaults = Prefs({}, settings.schema)
    for key, value in VALUES.items():
        assert defaults.get(key) != value, key
        await settings.set(user_id, key, value)
    await app.restart()
    prefs = await app.services.settings.prefs(user_id)
    assert {key: prefs.get(key) for key in VALUES} == VALUES


async def test_modes_go_on_after_a_restart(app: App) -> None:
    await connect(app)
    owner, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    for command in (".echo", ".ghost", ".antimat", ".ban казино"):
        await owner.send(command)
    user_id = await owner_user_id(app)
    for mode in (SOKRAT, ROAST, MEME, STALK):
        await app.services.modes.set(user_id, PARTNER_ID, mode, True, {"note": mode})
    before = {
        mode: await app.services.modes.get(user_id, PARTNER_ID, mode) for mode in (SOKRAT, ROAST, MEME, ECHO, GHOST, STALK, ANTIMAT, BAN)
    }
    assert all(enabled for enabled, _ in before.values())
    await app.restart()
    assert {mode: await app.services.modes.get(user_id, PARTNER_ID, mode) for mode in before} == before

    await partner.send("привет")
    assert [message.text for message in partner.chat.messages].count("привет") == 2, "echo"
    assert "привет" in dm_texts(app)[-1], "the ghost copy"
    await partner.send("го в казино")
    assert app.env.calls.count(DeleteBusinessMessages) and partner.chat.messages[-1].text != "го в казино", "the forbidden word"


async def test_print_goes_on_and_ends_in_time(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".print 5")
    await until(lambda: app.env.calls.count(SendChatAction) == 1)
    await app.restart()
    await until(lambda: app.env.calls.count(SendChatAction) == 2)
    user_id = await owner_user_id(app)
    (handle,) = app.services.tasks.find(user_id, task_type="print")
    await app.owner_in_business_chat().send(".unprint")
    assert not app.services.tasks.find(user_id, task_type="print")
    async with app.services.db.session() as s:
        assert [(row.id, row.status) for row in await s.scalars(select(ActiveTask))] == [(handle.task_id, "cancelled")]


async def test_print_that_ended_during_the_stop_does_not_start(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".print 5")
    await app.services.tasks.shutdown()
    async with app.services.db.session() as s:
        row = (await s.scalars(select(ActiveTask))).one()
        assert row.status == "running"
        row.configuration = {**row.configuration, "until": (datetime.now(UTC) - timedelta(seconds=1)).isoformat()}
    seen = app.env.calls.count(SendChatAction)
    await app.restart()
    await asyncio.sleep(0.05)
    assert app.services.tasks.count() == 0 and app.env.calls.count(SendChatAction) == seen


async def test_spam_does_not_go_on_and_the_owner_is_told(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send('.spam "привет" 100 0.2')

    def sent() -> int:
        return sum(call.text == "привет" for call in app.env.calls.all(SendMessage))

    await until(lambda: sent() >= 2)
    await app.restart()
    number = sent()
    assert f"прерван перезапуском бота (отправлено {number} из 100)" in dm_texts(app)[-1]
    await asyncio.sleep(0.5)
    assert sent() == number, "nothing is sent without a new command"
    assert app.services.tasks.count() == 0


@pytest.mark.parametrize("moment", ["writing down that it ended", "saving the result of the task"])
async def test_a_stop_right_after_the_last_message_is_not_called_an_interruption(
    app: App, monkeypatch: pytest.MonkeyPatch, moment: str
) -> None:
    await connect(app)
    reached = asyncio.Event()
    write_down, finish = AuditLog.log, TaskRepo.finish

    async def slow_log(self: AuditLog, user_id: int, action: str, *args: object, **details: object) -> None:
        if action == "spam.finish":
            reached.set()
            await asyncio.sleep(0.3)
        await write_down(self, user_id, action, *args, **details)  # type: ignore[arg-type]

    async def slow_finish(self: TaskRepo, *args: object) -> None:
        reached.set()
        await asyncio.sleep(0.3)
        await finish(self, *args)  # type: ignore[arg-type]

    if moment == "writing down that it ended":
        monkeypatch.setattr(AuditLog, "log", slow_log)
    else:
        monkeypatch.setattr(TaskRepo, "finish", slow_finish)
    await app.owner_in_business_chat().send('.spam "привет" 3 0.1')
    await asyncio.wait_for(reached.wait(), 3)
    monkeypatch.undo()
    before = dm_texts(app)
    await app.restart()
    assert dm_texts(app) == before, "all three were sent: there is nothing to warn about"
    async with app.services.db.session() as s:
        assert (await s.scalars(select(ActiveTask.status))).one() != "running"


async def test_only_one_print_runs_even_if_two_are_started_at_once(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)

    def target(chat_id: int) -> TaskTarget:
        return TaskTarget(user_id, OWNER_ID, chat_id, str(chat_id), "business", CONNECTION_ID, "ru")

    app.env.on(SendChatAction).returns(True)
    await asyncio.gather(*(app.services.typing.start(target(chat_id), 5) for chat_id in (PARTNER_ID, 7001, 7002, PARTNER_ID)))
    assert len(app.services.tasks.find(user_id, task_type="print")) == 1


async def test_planned_deletions_and_mutes_end_after_a_restart(app: App) -> None:
    await connect(app)
    chat = app.owner_in_business_chat()
    await chat.send(".ghost 1m")
    await chat.send("исчезну")
    group = app.owner.in_(GROUP_ID)
    await group.send(".mute 10m", fields={"reply_to_message": await said_in_group(app)})
    async with app.services.db.session() as s:
        assert (await s.scalars(select(Moderation))).one().target_user_id == MEMBER_ID
        await s.execute(update(Moderation).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    await app.restart()
    user_id = await owner_user_id(app)
    _, config = await app.services.modes.get(user_id, PARTNER_ID, VANISH)
    pending = [[message_id, int(time.time()) - 1, connection] for message_id, _, connection in config["pending"]]
    assert len(pending) == 1
    await app.services.modes.update_config(user_id, PARTNER_ID, VANISH, pending=pending)
    assert await app.services.ghost.process_vanish() == 1
    assert "исчезну" not in [message.text for message in chat.chat.messages]
    unmuted = app.env.calls.count(RestrictChatMember)
    await app.services.moderation.process_expired("ru")
    assert app.env.calls.count(RestrictChatMember) == unmuted + 1


async def said_in_group(app: App):  # type: ignore[no-untyped-def]
    member = app.env.user(MEMBER_ID).in_(GROUP_ID)
    await member.send("болтаю")
    return app.env.chat(GROUP_ID).messages[-1]


async def test_a_file_that_was_waiting_is_downloaded_after_the_restart(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.partner_in_business_chat().send("с фото")
    async with app.services.db.session() as s:
        message = (await s.scalars(select(StoredMessage))).one()
    media_id = await attach_photo(app, message.message_id)
    app.env.world.files["photo-id"] = b"\xff\xd8 picture"
    await app.restart()

    async def status() -> str:
        async with app.services.db.session() as s:
            return str(await s.scalar(select(MediaFile.status).where(MediaFile.id == media_id)))

    async with asyncio.timeout(3):
        while await status() != "saved":
            await asyncio.sleep(0.02)


@pytest.mark.parametrize("command", ["/start", "/menu", "/settings", "/pro", ".help"])
async def test_an_old_menu_and_commands_work_after_a_restart(app: App, command: str) -> None:
    await app.owner.send("/menu")
    menu = last_menu(app)
    await app.restart()
    await app.owner.click(buttons_of(menu)[0], message=menu)
    await app.owner.send(command)
    app.env.assert_updates_handled()
