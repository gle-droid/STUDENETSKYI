""".burn: one message of the owner that deletes itself for both sides."""

from __future__ import annotations

import asyncio
import time

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import DeleteBusinessMessages, SendMessage

from app.commands.errors import UsageError
from app.commands.implementations.burn import BurnArgs, parse_burn
from app.commands.parser import parse_command
from app.services.chat_modes import BURN
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts, modes_on, owner_user_id


@pytest.fixture(autouse=True)
def short_times(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.commands.implementations.burn.MIN_BURN", 1)
    monkeypatch.setattr("app.services.burn_service.PAUSES", (0.01, 0.01))


def in_chat(app: App) -> list[str | None]:
    return [message.text for message in app.owner_in_business_chat().chat.messages]


async def until_gone(app: App, text: str, limit: float = 3.0) -> float:
    started = time.monotonic()
    while text in in_chat(app):
        assert time.monotonic() - started < limit, "the message is still there"
        await asyncio.sleep(0.02)
    return time.monotonic() - started


@pytest.mark.parametrize(
    ("command", "seconds", "text"),
    [
        (".burn 30 sec привет", 30, "привет"),
        (".burn 30sec привет", 30, "привет"),
        (".burn 30 сек привет как дела", 30, "привет как дела"),
        (".burn 30с привет", 30, "привет"),
        (".burn 30 привет", 30, "привет"),
        (".burn 5 мин две\nстроки", 300, "две\nстроки"),
        (".burn 2h код 1234", 7200, "код 1234"),
        ('.burn 30 sec "в кавычках"', 30, "в кавычках"),
        ('.burn 30 sec он сказал "да" и ушёл', 30, 'он сказал "да" и ушёл'),
        (".burn 10 5 минут осталось", 10, "5 минут осталось"),
    ],
)
def test_time_and_text(command: str, seconds: int, text: str) -> None:
    parsed = parse_command(command)
    assert parsed is not None and parse_burn(parsed) == BurnArgs(seconds, text)


@pytest.mark.parametrize("command", [".burn", ".burn привет", ".burn 30 sec", ".burn 0 sec эй", ".burn 2 days эй", ".burn 30яблок эй"])
def test_without_a_time_or_a_text_nothing_is_sent(command: str) -> None:
    parsed = parse_command(command)
    assert parsed is not None
    with pytest.raises(UsageError):
        parse_burn(parsed)


async def test_the_message_disappears_in_time_and_only_it(app: App) -> None:
    await connect(app)
    chat = app.owner_in_business_chat()
    await chat.send("останусь")
    await chat.send(".burn 1 sec секрет")
    assert in_chat(app) == ["останусь", "секрет"], "the command itself is gone at once"
    assert await until_gone(app, "секрет") > 0.8
    assert in_chat(app) == ["останусь"]
    await asyncio.sleep(0.05)
    assert BURN not in await modes_on(app)


async def test_two_messages_burn_each_in_its_own_time(app: App) -> None:
    await connect(app)
    chat = app.owner_in_business_chat()
    await chat.send(".burn 2 sec второй")
    await chat.send(".burn 1 sec первый")
    await until_gone(app, "первый")
    assert in_chat(app) == ["второй"]
    await until_gone(app, "второй")


async def test_the_command_with_the_secret_never_stays(app: App) -> None:
    await connect(app)
    await app.services.settings.set(await owner_user_id(app), "business.delete_commands", False)
    await app.owner_in_business_chat().send(".burn 1 sec секрет")
    assert in_chat(app) == ["секрет"]


async def test_without_the_right_to_delete_nothing_is_sent(app: App) -> None:
    await connect(app)
    info = await app.services.business.get(CONNECTION_ID)
    assert info is not None
    info.rights["can_delete_all_messages"] = False
    sent = app.env.calls.count(SendMessage)
    await app.owner_in_business_chat().send(".burn 1 sec секрет")
    assert "секрет" not in in_chat(app)
    assert app.env.calls.count(SendMessage) > sent and "Удаление сообщений" in dm_texts(app)[-1]


async def test_a_restart_does_not_save_the_message(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".burn 1h секрет")
    await app.owner_in_business_chat().send(".burn 2 sec скоро")
    user_id = await owner_user_id(app)
    _, config = await app.services.modes.get(user_id, PARTNER_ID, BURN)
    late = [[config["pending"][0][0], int(time.time()) - 5, CONNECTION_ID], config["pending"][1]]
    await app.services.modes.update_config(user_id, PARTNER_ID, BURN, pending=late)
    await app.restart()
    await until_gone(app, "секрет", 1.0)
    assert "скоро" in in_chat(app)
    await until_gone(app, "скоро")


async def test_turning_everything_off_does_not_leave_the_message(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".burn 1 sec секрет")
    user_id = await owner_user_id(app)
    await app.services.modes.disable_all(user_id)
    await app.services.switch.set(user_id, "burn", False)
    await until_gone(app, "секрет")


async def test_a_short_failure_of_telegram_is_waited_out(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.integrations.telegram.RETRY_DELAY", 0.01)
    await connect(app)
    await app.owner_in_business_chat().send(".burn 1 sec секрет")
    method = DeleteBusinessMessages(business_connection_id=CONNECTION_ID, message_ids=[1])
    app.env.on(DeleteBusinessMessages).raises(TelegramNetworkError(method=method, message="down"), times=4)
    await until_gone(app, "секрет")


async def test_a_refusal_is_told_to_the_owner(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".burn 1 sec секрет")
    method = DeleteBusinessMessages(business_connection_id=CONNECTION_ID, message_ids=[1])
    app.env.on(DeleteBusinessMessages).raises(TelegramBadRequest(method=method, message="no rights"))
    await asyncio.sleep(1.4)
    assert "Не получилось удалить" in dm_texts(app)[-1]
    assert BURN not in await modes_on(app), "not tried forever"
