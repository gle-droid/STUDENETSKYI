"""Rubbish in the database: a half-written value, a hand-made change, data of an old version. The bot must go on working."""

from __future__ import annotations

import logging
import random
from collections.abc import Iterator

import pytest
from sqlalchemy import select, text, update

from app.database.models import ActiveTask, ChatSetting, StoredMessage, UserSetting
from app.services.chat_modes import ANTIMAT, BAN, ECHO, GHOST, MEME, ROAST, SOKRAT, STALK, VANISH
from app.services.message_store import MessageStore
from tests.conftest import CONNECTION_ID, OWNER_ID, PARTNER_ID, App, sqlite_only
from tests.crawler import ErrorLog, crawl
from tests.test_archive import build, fill, request
from tests.test_business import connect, dm_texts, owner_user_id
from tests.test_money import people

RUBBISH = [
    *(None, True, "", "x", "\x00", "🤡" * 500, -1, 0, 10**30, 1.5),
    *([], [None], ["a", 1], {}, {"a": {"b": []}}, [[1, 2, 3]], [[1, 2, "x"]]),
]
MODES = [ECHO, SOKRAT, ROAST, MEME, GHOST, VANISH, STALK, ANTIMAT, BAN, "mute", "bull"]
NOT_JSON = ["", "{", "{'a': 1}", "[1, 2", "nul", "\x00\x01", '{"enabled": tru']


@pytest.fixture
def errors() -> Iterator[ErrorLog]:
    log = ErrorLog()
    logging.getLogger().addHandler(log)
    yield log
    logging.getLogger().removeHandler(log)


def mode_row(user_id: int, mode: str, configuration: object) -> ChatSetting:
    return ChatSetting(user_id=user_id, chat_id=PARTNER_ID, feature=mode, is_enabled=True, configuration=configuration)


async def everything_works(app: App, errors: ErrorLog) -> None:
    await app.owner.send("/start")
    partner = app.partner_in_business_chat()
    await partner.send("привет")
    for message in [m for m in partner.chat.messages if m.from_user.id == PARTNER_ID]:  # a mute may have deleted it
        await partner.edit(message, "привет!")
    await app.owner_in_business_chat().send("и тебе")
    for command in (".help", "/settings", "/pro", ".antichat"):
        await app.owner.send(command)
    app.env.assert_updates_handled()
    assert errors.lines == []


@pytest.mark.parametrize("seed", range(6))
async def test_wrong_values_of_settings_and_modes(app: App, errors: ErrorLog, seed: int) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    choose = random.Random(seed)
    async with app.services.db.session() as s:
        for key in app.services.settings.schema:
            if not key.startswith("pro."):  # Pro is not over: every function has to be reached
                await s.execute(text("delete from user_settings where user_id = :u and setting_key = :k"), {"u": user_id, "k": key})
                s.add(UserSetting(user_id=user_id, setting_key=key, setting_value=choose.choice(RUBBISH)))
        s.add(UserSetting(user_id=user_id, setting_key="removed.long.ago", setting_value={"x": 1}))
        for mode in MODES:
            names = ("delay", "pending", "words", "own", "count", "until", "day", "replies", "name", "last_seen", "every", "min", "max")
            config = {name: choose.choice(RUBBISH) for name in names}
            s.add(mode_row(user_id, mode, choose.choice([config, *RUBBISH])))
    await app.restart()
    await everything_works(app, errors)


@sqlite_only
@pytest.mark.parametrize("broken", NOT_JSON)
async def test_values_that_are_not_even_json(app: App, errors: ErrorLog, broken: str) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.partner_in_business_chat().send("старое сообщение")
    user_id = await owner_user_id(app)
    async with app.services.db.session() as s:
        for name in ("echo", "ghost", "stalk", "vanish"):
            s.add(mode_row(user_id, name, {}))
        await s.flush()
        for table, column in (
            ("user_settings", "setting_value"),
            ("chat_settings", "configuration"),
            ("messages", "edit_history"),
            ("logs", "details"),
        ):
            await s.execute(text(f"update {table} set {column} = :broken"), {"broken": broken})
    await app.restart()
    await everything_works(app, errors)
    assert "повреж" not in " ".join(dm_texts(app)), "people are not bothered with it"


@sqlite_only
async def test_damaged_rights_of_the_connection_are_asked_again(app: App, errors: ErrorLog) -> None:
    await connect(app)
    async with app.services.db.session() as s:
        await s.execute(text("update business_connections set permissions = '{'"))
    await app.restart()
    info = await app.services.business.get(CONNECTION_ID)
    assert info is not None and info.can("can_reply")
    assert errors.lines == []


async def test_damaged_tasks_do_not_stop_the_start(app: App, errors: ErrorLog) -> None:
    await app.owner.send("/start")
    user_id = await owner_user_id(app)
    good = {"user_id": user_id, "owner_telegram_id": OWNER_ID, "chat_id": 5, "kind": "business", "lang": "ru"}
    configs = [
        *RUBBISH,
        good,
        {**good, "until": "вчера"},
        {**good, "until": None},
        {**good, "until": "2030-01-01T00:00:00"},
        {**good, "lang": 5},
    ]
    async with app.services.db.session() as s:
        for task_type in ("print", "spam", "unknown"):
            for config in configs:
                s.add(ActiveTask(user_id=user_id, chat_id=5, task_type=task_type, configuration=config, status="running"))
    await app.restart()
    assert errors.lines == []
    async with app.services.db.session() as s:
        states = set(await s.scalars(select(ActiveTask.status)))
    assert states <= {"interrupted", "running", "failed"} and "interrupted" in states
    await app.services.tasks.shutdown()


@pytest.mark.parametrize("until", ["x", 10**30, -1, 1.5, [], None])
async def test_the_menu_can_be_walked_with_rubbish_in_the_database(app: App, until: object) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await owner_user_id(app)
    choose = random.Random(str(until))
    async with app.services.db.session() as s:
        for mode in MODES:
            s.add(mode_row(user_id, mode, {"pending": 5, "words": 7, "until": until}))
        for key in ("sound.custom", "bull.custom", "commands.disabled", "timezone", "lang", "bull.min", "print.minutes"):
            s.add(UserSetting(user_id=user_id, setting_key=key, setting_value=choose.choice(RUBBISH)))
    await app.restart()
    await app.owner.send("/menu")
    report = await crawl(app, OWNER_ID)
    assert len(report.pressed) > 60 and report.problems == []


@pytest.mark.parametrize("history", [7, "x", {"a": 1}, None, [5, None]])
async def test_an_edit_is_saved_whatever_the_history_was(app: App, errors: ErrorLog, history: object) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    partner = app.partner_in_business_chat()
    await partner.send("раз")
    async with app.services.db.session() as s:
        await s.execute(update(StoredMessage).values(edit_history=history))
    await partner.edit(partner.chat.messages[-1], "два")
    async with app.services.db.session() as s:
        row = (await s.scalars(select(StoredMessage))).one()
    assert (row.text, row.edit_history[-1]["text"]) == ("два", "раз")
    assert errors.lines == []


async def test_good_forbidden_words_work_among_damaged_ones(app: App, errors: ErrorLog) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    async with app.services.db.session() as s:
        s.add(mode_row(user_id, BAN, {"words": [5, None, "", " ", ["x"], "казино"], "count": "много"}))
    partner = app.partner_in_business_chat()
    await partner.send("пошли в казино")
    await partner.send("5 минут")
    assert [m.text for m in partner.chat.messages] == ["5 минут"]
    await app.owner_in_business_chat().send(".ban")
    assert "• казино\n\nУдалено сообщений: 1" in dm_texts(app)[-1]
    assert errors.lines == []


@sqlite_only
async def test_an_archive_with_strange_rows(app: App) -> None:
    user_id = await fill(app, 4)
    strange = "text = null, sender_name = null, message_type = 'что-то новое', reply_to_message_id = -5, edit_history = '7'"
    async with app.services.db.session() as s:
        await s.execute(text(f"update messages set {strange} where message_id < 4"))
        await s.execute(text("update messages set edit_history = '[1, null, {\"text\": 5}, {}]' where message_id = 2"))
        await s.execute(text("update messages set timestamp = '0001-01-01 00:00:00.000000' where message_id = 1"))
        await s.execute(text("update messages set timestamp = '9999-12-31 23:59:59.000000' where message_id = 3"))
    (part,), (page,) = await build(app, request(user_id))
    assert part.messages == 4 and "сообщение 4" in page and page.rstrip().endswith("</html>")


@sqlite_only
async def test_a_damaged_payment_record_does_not_stop_payments(app: App) -> None:
    owner, _ = await people(app)
    async with app.services.db.session() as s:
        for details in ("{", "[]", '{"tx": 5}'):
            values = {"u": owner.id, "d": details}
            await s.execute(text("insert into logs (user_id, action, status, details, created_at) " + PAID), values)
    audit = app.services.audit
    assert not await audit.payment_known("charge_1%")
    await audit.log(owner.id, "pro.paid", stars=99, tx="charge_1%")
    assert await audit.payment_known("charge_1%")
    assert not any([await audit.payment_known(tx) for tx in ("charge_1", "charge_12", "chargex1%", "CHARGE_1%", "", "%")])
    assert (await app.services.admin_stats.collect()).subscriptions.total == 99


PAID = "values (:u, 'pro.paid', 'ok', :d, '2026-01-01 00:00:00.000000')"


def test_the_store_accepts_only_its_own_folder(app: App) -> None:
    store: MessageStore = app.services.store
    for path in ("../../etc/passwd", "/etc/passwd", "media/../../x", "media", ""):
        assert store.absolute(path) is None
