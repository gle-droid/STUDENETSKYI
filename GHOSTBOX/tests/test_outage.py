"""Telegram refuses, limits or does not answer at all: commands explain it in plain words, modes keep working."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from typing import Any

import pytest
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.methods import (
    DeleteBusinessMessages,
    GetBusinessConnection,
    RestrictChatMember,
    SendChatAction,
    SendMessage,
    TelegramMethod,
)
from sqlalchemy import select

from app.database.models import ActiveTask, Moderation
from app.i18n import t
from app.services import chat_modes
from tests.conftest import CONNECTION_ID, GROUP_ID, OWNER_ID, PARTNER_ID, App, until
from tests.crawler import ErrorLog, press
from tests.screens import buttons_of, last_menu, menu_text
from tests.test_ai import FakeFactory
from tests.test_business import connect, dm_texts, owner_user_id
from tests.test_command_matrix import BUSINESS_CASES, config_overrides, fake_ai  # noqa: F401  (fixtures)

MakeError = Callable[[TelegramMethod[Any]], TelegramAPIError]
ERRORS: dict[str, tuple[MakeError, str]] = {
    "network": (lambda method: TelegramNetworkError(method, "HTTP Client says - ClientConnectorError"), t("ru", "err.telegram_down")),
    "server": (lambda method: TelegramServerError(method, "Bad Gateway"), t("ru", "err.telegram_down")),
    "flood": (lambda method: TelegramRetryAfter(method, "Too Many Requests", retry_after=3600), t("ru", "err.flood_long", time="60 минут")),
    "forbidden": (lambda method: TelegramForbiddenError(method, "Forbidden: bot was blocked by the user"), t("ru", "err.forbidden")),
    "no peer": (lambda method: TelegramBadRequest(method, "Bad Request: BUSINESS_PEER_INVALID"), t("ru", "err.forbidden")),
    "refused": (lambda method: TelegramBadRequest(method, "Bad Request: SOMETHING_NEW"), t("ru", "err.generic")),
}
TECHNICAL = re.compile(r"\b(?!GHOSTBOX)[A-Z_]{8,}|Bad (Request|Gateway)|Forbidden|Client says|Error", re.ASCII)


@pytest.fixture
def trial_from_start() -> bool:
    return True


class Outage(BaseRequestMiddleware):
    """While switched on, the requests chosen by `applies` end with the error."""

    def __init__(self, app: App, error: str = "network", applies: Callable[[TelegramMethod[Any]], bool] = lambda _: True) -> None:
        self.make_error = ERRORS[error][0]
        self.applies = applies
        self.on = True
        self.failed: list[str] = []
        app.env.bot.session.middleware(self)

    async def __call__(self, make_request, bot, method):  # type: ignore[no-untyped-def]
        if self.on and self.applies(method):
            self.failed.append(type(method).__name__)
            raise self.make_error(method)
        return await make_request(bot, method)


def into_partner_chat(method: TelegramMethod[Any]) -> bool:
    return getattr(method, "business_connection_id", None) == CONNECTION_ID


@pytest.fixture
def errors_logged():  # type: ignore[no-untyped-def]
    log = ErrorLog()
    logging.getLogger().addHandler(log)
    yield log.lines
    logging.getLogger().removeHandler(log)


@pytest.mark.parametrize("error", ERRORS)
async def test_every_command_survives_a_closed_chat(app: App, fake_ai: FakeFactory, errors_logged: list[str], error: str) -> None:  # noqa: F811
    await connect(app)
    chat = app.owner_in_business_chat()
    outage = Outage(app, error, into_partner_chat)
    texts_before = len(dm_texts(app))
    for command in [*[case[0] for case in BUSINESS_CASES], '.spam "эй" 2', ".sokrat", ".bull 2", '.roast "опаздывает"']:
        app.services.dispatcher._last_use.clear()
        await chat.send(command)
    await until(lambda: not app.services.tasks.find(1, task_type="spam"))
    assert "SendMessage" in outage.failed
    assert not errors_logged, errors_logged[:3]
    raw = [text for text in dm_texts(app)[texts_before:] if TECHNICAL.search(re.sub(r"<[^>]+>", "", text))]
    assert not raw, raw[:3]


@pytest.mark.parametrize("error", ["network", "server"])
async def test_people_do_not_notice_a_short_failure(app: App, error: str) -> None:
    """The first request of every kind gets no answer, the second one works."""
    await app.owner.send("/start")
    failed: set[str] = set()

    def first_of_its_kind(method: TelegramMethod[Any]) -> bool:
        kind = type(method).__name__
        if kind in failed:
            return False
        failed.add(kind)
        return True

    Outage(app, error, first_of_its_kind)
    await app.owner.send("/menu")
    menu = last_menu(app)
    await press(app, OWNER_ID, menu, "n:help")
    assert last_menu(app).message_id == menu.message_id and "Как это работает" in menu_text(app)
    await app.owner.send("/cancel")
    assert dm_texts(app)[-1] == t("ru", "cancelled")
    assert failed >= {"SendRichMessage", "EditMessageText", "AnswerCallbackQuery", "SendMessage"}
    assert t("ru", "err.generic") not in dm_texts(app)


async def test_the_connection_is_asked_for_again(app: App) -> None:
    """A new database does not know the connection yet: one lost request must not cost the first message."""
    await app.owner.send("/start")
    outage = Outage(app, "network", lambda method: isinstance(method, GetBusinessConnection) and not outage.failed)
    await app.owner_in_business_chat().send(".echo")
    assert outage.failed == ["GetBusinessConnection"]
    assert await app.services.echo.is_enabled(await owner_user_id(app), PARTNER_ID)


@pytest.mark.parametrize("error", ERRORS)
async def test_spam_tells_how_many_were_sent_and_why_it_stopped(app: App, error: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.spam_service.PEER_PAUSE", 0)
    await connect(app)
    chat = app.owner_in_business_chat()
    outage = Outage(app, error, lambda method: into_partner_chat(method) and isinstance(method, SendMessage))
    outage.on = False

    def sent() -> int:
        return len([m for m in chat.chat.messages if m.text == "эй"])

    await chat.send('.spam "эй" 50 0.1')
    await until(lambda: sent() >= 3)
    outage.on = True
    await until(lambda: not app.services.tasks.count())
    done = sent()
    assert dm_texts(app)[-1] == t("ru", "spam.failed", sent=done, count=50, reason=ERRORS[error][1])
    for _ in range(100):  # the end of a task is written down right after the task leaves the list
        async with app.services.db.session() as s:
            row = await s.scalar(select(ActiveTask).order_by(ActiveTask.id.desc()))
        if row.status != "running":
            break
        await asyncio.sleep(0.02)
    assert (row.status, row.configuration["sent"]) == ("failed", done)

    outage.on = False
    app.services.dispatcher._last_use.clear()
    await chat.send('.spam "снова" 2 0.1')
    await until(lambda: len([m for m in chat.chat.messages if m.text == "снова"]) == 2)


async def test_typing_outlives_a_short_outage_and_explains_a_long_one(app: App) -> None:
    await connect(app)
    app.services.typing.refresh_seconds = 0.02
    outage = Outage(app, "network", lambda method: isinstance(method, SendChatAction))
    outage.on = False
    await app.owner_in_business_chat().send(".print 5")
    await until(lambda: app.env.calls.count(SendChatAction) > 2)
    outage.on = True
    await until(lambda: len(outage.failed) >= 4)
    outage.on = False
    before = app.env.calls.count(SendChatAction)
    await until(lambda: app.env.calls.count(SendChatAction) > before + 5)
    assert app.services.tasks.count() == 1, "a few seconds without Telegram change nothing"
    outage.on = True
    await until(lambda: not app.services.tasks.count())
    assert dm_texts(app)[-1] == t("ru", "print.failed", reason=t("ru", "err.telegram_down"))


async def test_a_command_works_even_if_its_message_cannot_be_deleted(app: App) -> None:
    await connect(app)
    outage = Outage(app, "network", lambda method: isinstance(method, DeleteBusinessMessages))
    await app.owner_in_business_chat().send(".echo")
    assert outage.failed
    assert await app.services.echo.is_enabled(await owner_user_id(app), PARTNER_ID)


async def test_a_failed_echo_does_not_stop_the_other_modes(app: App, fake_ai: FakeFactory, errors_logged: list[str]) -> None:  # noqa: F811
    await connect(app)
    user_id = await owner_user_id(app)
    for mode in (chat_modes.ECHO, chat_modes.SOKRAT):
        await app.services.modes.set(user_id, PARTNER_ID, mode, True)
    app.services.sokrat.debounce = 0.01
    outage = Outage(app, "network", lambda method: into_partner_chat(method) and getattr(method, "text", None) == "привет")
    await app.partner_in_business_chat().send("привет")
    partner_chat = app.partner_in_business_chat().chat
    await until(lambda: any(m.text == "Ответ от ИИ. Всё работает." for m in partner_chat.messages))
    assert len(outage.failed) == 3, "echo tried three times"
    assert not errors_logged


async def test_an_ai_answer_that_cannot_be_sent_is_reported(app: App, fake_ai: FakeFactory, errors_logged: list[str]) -> None:  # noqa: F811
    await connect(app)
    user_id = await owner_user_id(app)
    await app.services.modes.set(user_id, PARTNER_ID, chat_modes.SOKRAT, True)
    app.services.sokrat.debounce = 0.01
    app.services.sokrat.cooldown = 0.01
    outage = Outage(app, "server", lambda method: into_partner_chat(method) and isinstance(method, SendMessage))
    partner = app.partner_in_business_chat()
    await partner.send("привет")
    expected = t("ru", "sokrat.error_notice", chat="Марина", reason=t("ru", "err.telegram_down"))
    await until(lambda: dm_texts(app)[-1] == expected)
    outage.on = False
    await partner.send("ты тут?")
    await until(lambda: any(m.text == "Ответ от ИИ. Всё работает." for m in partner.chat.messages))
    assert not errors_logged


@pytest.mark.parametrize(
    ("answer", "key"),
    [
        ("Bad Request: method is available only for supergroups", "err.need_supergroup"),
        ("Bad Request: not enough rights to restrict/unrestrict chat member", "err.no_rights"),
        ("Bad Request: CHAT_ADMIN_REQUIRED", "err.no_rights"),
        ("Bad Request: PARTICIPANT_ID_INVALID", "err.generic"),
    ],
)
async def test_a_refused_mute_is_explained_and_not_remembered(app: App, answer: str, key: str) -> None:
    await app.owner.send("/start")
    group = app.owner.in_(GROUP_ID)
    await app.env.user(3003).in_(GROUP_ID).send("привет")
    with app.env.on(RestrictChatMember).raises(TelegramBadRequest, answer):
        await group.send(".mute @petya 1h")
        assert app.env.chat(GROUP_ID).messages[-1].text == t("ru", key)
        await group.send(".unmute @petya")
        assert app.env.chat(GROUP_ID).messages[-1].text == t("ru", key)
    async with app.services.db.session() as s:
        assert not (await s.scalars(select(Moderation))).all()


async def test_nothing_answers_at_all_and_then_everything_works_again(app: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    await connect(app)
    outage = Outage(app, "network")
    chat = app.owner_in_business_chat()
    async with asyncio.timeout(20):
        for text in ("/start", "/settings", ".help", "просто текст"):
            await app.owner.send(text)
        for command in ('.spam "эй" 3', ".echo", ".print", ".roast", ".antichat"):
            await chat.send(command)
        await app.partner_in_business_chat().send("привет")
        await until(lambda: not app.services.tasks.find(1, task_type="spam"))
    assert outage.failed
    outage.on = False
    app.services.dispatcher._last_use.clear()
    await app.owner.send("/start")
    assert t("ru", "menu.functions") in [b.text for b in buttons_of(last_menu(app))], "the menu is back"
    await chat.send('.spam "эй" 2')
    await until(lambda: len([m for m in chat.chat.messages if m.text == "эй"]) == 2)
