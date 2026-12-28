"""Both people in a chat use GHOSTBOX: their automatic modes must not answer each other without end."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.methods import SendMessage, SendPhoto, SendSticker
from aiogram.types import Chat, Message, Sticker, User
from sqlalchemy import select

from app.database.models import StoredMessage
from app.handlers import business
from app.services import auto_answers, chat_modes
from app.services.auto_answers import AutoAnswers
from app.services.meme_source import Meme
from tests.conftest import CONNECTION_ID, OWNER_ID, PARTNER_CONNECTION_ID, PARTNER_ID, App
from tests.test_ai import FakeFactory
from tests.test_business import connect, owner_user_id
from tests.test_command_matrix import config_overrides, fake_ai  # noqa: F401  (fixtures)

OTHER_SIDE = {CONNECTION_ID: (OWNER_ID, PARTNER_CONNECTION_ID), PARTNER_CONNECTION_ID: (PARTNER_ID, CONNECTION_ID)}
STICKER = Sticker(file_id="s", file_unique_id="s-unique", type="regular", width=1, height=1, is_animated=False, is_video=False)


class BothSides(BaseRequestMiddleware):
    """Telegram brings what the bot writes for one person to the connection of the other one, as an ordinary message."""

    def __init__(self, app: App) -> None:
        self.app = app
        self.written: list[tuple[str, str]] = []  # (whose connection, text)
        self.busy: set[asyncio.Task[Any]] = set()
        app.env.bot.session.middleware(self)

    async def __call__(self, make_request, bot, method):  # type: ignore[no-untyped-def]
        result = await make_request(bot, method)
        connection = getattr(method, "business_connection_id", None)
        if connection in OTHER_SIDE and isinstance(method, SendMessage | SendPhoto | SendSticker):
            self.written.append((connection, getattr(method, "text", None) or type(method).__name__))
            writer, other = OTHER_SIDE[connection]
            chat = self.app.env.user(writer).in_(writer, business=other)
            copy = chat.send(method.text) if isinstance(method, SendMessage) else chat.send(None, fields={"sticker": STICKER})
            task = asyncio.create_task(copy)
            self.busy.add(task)
            task.add_done_callback(self.busy.discard)
        return result

    async def quiet(self) -> None:
        """Wait until nobody has written anything for a while."""
        async with asyncio.timeout(20):
            seen = -1
            while seen != len(self.written) or self.busy:
                seen = len(self.written)
                await asyncio.sleep(0.25)


class Pictures:
    async def pick(self, key: tuple[int, int]) -> Meme:
        return Meme(url="https://example.com/meme.jpg", is_animation=False)

    async def close(self) -> None:
        return None


@pytest.fixture
async def both(app: App, fake_ai: FakeFactory) -> BothSides:  # noqa: F811
    await connect(app)
    await app.partner.send("/start")
    await app.env.user(PARTNER_ID).in_(OWNER_ID, business=PARTNER_CONNECTION_ID).enable_business_connection()
    for service in (
        app.services.sokrat,
        app.services.roast_mode,
        app.services.meme_mode,
        app.services.rhyme_mode,
        app.services.role_mode,
        app.services.twin_mode,
    ):
        service.debounce = service.cooldown = 0.01
    app.services.meme_mode.source = Pictures()  # type: ignore[assignment]
    business._bull_last.clear()
    return BothSides(app)


async def switch_on(app: App, owner_mode: str | None, partner_mode: str | None) -> None:
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert partner is not None
    if owner_mode:
        await app.services.modes.set(await owner_user_id(app), PARTNER_ID, owner_mode, True)
    if partner_mode:
        await app.services.modes.set(partner.id, OWNER_ID, partner_mode, True)


@pytest.mark.parametrize(
    "partner_mode",
    [chat_modes.ECHO, chat_modes.SOKRAT, chat_modes.ROAST, chat_modes.RHYME, chat_modes.ROLE, chat_modes.TWIN, "bull"],
)
@pytest.mark.parametrize("owner_mode", [chat_modes.ECHO, chat_modes.SOKRAT, chat_modes.ROAST, chat_modes.RHYME, "bull"])
async def test_two_automatic_modes_do_not_talk_to_each_other(
    app: App,
    both: BothSides,
    fake_ai: FakeFactory,  # noqa: F811
    owner_mode: str,
    partner_mode: str,
) -> None:
    await switch_on(app, owner_mode, partner_mode)
    await app.partner_in_business_chat().send("привет")
    await both.quiet()
    assert {connection for connection, _ in both.written} == {CONNECTION_ID}, "only the message of a person is answered"
    assert 1 <= len(both.written) <= (3 if owner_mode == "bull" else 1)
    assert len(fake_ai.provider.requests) == (owner_mode in (chat_modes.SOKRAT, chat_modes.ROAST))


@pytest.mark.parametrize("partner_mode", [chat_modes.ECHO, chat_modes.MEME, chat_modes.SOKRAT, chat_modes.ROAST, "bull"])
async def test_an_automatic_picture_does_not_start_an_endless_talk(app: App, both: BothSides, partner_mode: str) -> None:
    """What a picture will look like is known only after it was sent, so it may get one answer. That one is the last."""
    await switch_on(app, chat_modes.MEME, partner_mode)
    await app.partner_in_business_chat().send("привет")
    await both.quiet()
    written = [connection for connection, _ in both.written]
    assert written[0] == CONNECTION_ID
    assert set(written[1:]) <= {PARTNER_CONNECTION_ID}
    assert len(written) <= (4 if partner_mode == "bull" else 2)


async def test_a_sticker_is_echoed_once(app: App, both: BothSides) -> None:
    await switch_on(app, chat_modes.ECHO, chat_modes.ECHO)
    await app.partner_in_business_chat().send(None, fields={"sticker": STICKER})
    await both.quiet()
    assert both.written == [(CONNECTION_ID, "SendSticker")]


async def test_the_same_words_typed_by_the_person_are_answered(app: App, both: BothSides) -> None:
    await switch_on(app, chat_modes.ECHO, chat_modes.ECHO)
    await app.partner_in_business_chat().send("привет")
    await both.quiet()
    assert both.written == [(CONNECTION_ID, "привет")]
    # The owner types by hand exactly what the bot has just written for them.
    await app.env.user(OWNER_ID).in_(OWNER_ID, business=PARTNER_CONNECTION_ID).send("привет")
    await both.quiet()
    assert both.written == [(CONNECTION_ID, "привет"), (PARTNER_CONNECTION_ID, "привет")]


async def test_archives_and_ghost_mode_keep_what_was_written_automatically(app: App, both: BothSides) -> None:
    await switch_on(app, chat_modes.ECHO, chat_modes.GHOST)
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    await app.services.settings.set(partner.id, "storage.enabled", True)
    await app.partner_in_business_chat().send("привет")
    await both.quiet()
    async with app.services.db.session() as s:
        saved = (await s.scalars(select(StoredMessage).where(StoredMessage.user_id == partner.id))).all()
    assert [(row.text, row.is_outgoing) for row in saved] == [("привет", False)]
    assert any("привет" in (m.text or "") for m in app.env.chat(PARTNER_ID).messages if m.from_user.is_bot), "the ghost copy"


def test_an_answer_is_remembered_for_its_reader_and_only_for_a_while(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1000.0
    monkeypatch.setattr(auto_answers, "time", SimpleNamespace(monotonic=lambda: now))
    message = Message(message_id=1, date=datetime.now(UTC), chat=Chat(id=5, type="private"), text="да ладно")
    answers = AutoAnswers()
    answers.note(1, " да  ладно\n")
    answers.note(1, "да ладно")
    assert not answers.take(2, message), "somebody else got the same words"
    assert [answers.take(1, message) for _ in range(3)] == [True, True, False]
    answers.note(1, "да ладно")
    now += auto_answers.REMEMBER_SECONDS + 1
    assert not answers.take(1, message)
    answers.note(1, "да ладно")
    now += auto_answers.REMEMBER_SECONDS + 1
    answers.note(1, "да ладно")
    assert [answers.take(1, message) for _ in range(2)] == [True, False], "the old note does not add up with the new one"


@pytest.mark.parametrize("mode", [chat_modes.ECHO, chat_modes.SOKRAT, chat_modes.ROAST, chat_modes.MEME, "bull"])
async def test_other_bots_get_no_automatic_answers(app: App, both: BothSides, fake_ai: FakeFactory, mode: str) -> None:  # noqa: F811
    """A bot answers every message: together with an automatic mode it would never stop."""
    await switch_on(app, mode, None)
    a_bot = User(id=PARTNER_ID, is_bot=True, first_name="Чужой бот")
    await app.partner_in_business_chat().send("Выберите пункт меню", fields={"from_user": a_bot})
    await both.quiet()
    assert both.written == []
    assert fake_ai.provider.requests == []


def test_the_texts_themselves_are_not_kept() -> None:
    answers = AutoAnswers()
    answers.note(1, "очень личный текст")
    assert "личный" not in repr(vars(answers))
