"""What the live log showed: failures that no crash and no error told about."""

from __future__ import annotations

import asyncio
import logging

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.methods import DeleteBusinessMessages, EditMessageText, SendChatAction, SendMessage

from app.services import animations_dots
from tests.conftest import CONNECTION_ID, PARTNER_ID, App, until
from tests.test_ai import FakeFactory
from tests.test_anim import finished
from tests.test_business import connect, dm_texts
from tests.test_command_matrix import config_overrides, fake_ai  # noqa: F401  (fixtures)
from tests.test_outage import Outage, into_partner_chat


def in_chat(app: App, method: type) -> list:  # type: ignore[type-arg]
    return [c for c in app.env.calls.all(method) if c.chat_id == PARTNER_ID and c.business_connection_id == CONNECTION_ID]


class Lapses(Outage):
    """Telegram refuses the requests with these numbers, the others work."""

    def __init__(self, app: App, error: str, numbers: set[int], kind: type = SendMessage) -> None:
        self.numbers, self.seen = numbers, 0
        super().__init__(app, error, lambda method: isinstance(method, kind) and into_partner_chat(method) and self._count())

    def _count(self) -> bool:
        self.seen += 1
        return self.seen in self.numbers


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.integrations.telegram.RETRY_DELAY", 0)
    monkeypatch.setattr("app.services.spam_service.PEER_PAUSE", 0, raising=False)


# ---------------------------------------------------------------------- .spam
async def test_spam_goes_on_when_telegram_loses_the_chat_for_a_moment(app: App) -> None:
    await connect(app)
    Lapses(app, "no peer", {5, 6, 7, 8, 9})
    await app.owner_in_business_chat().send(".spam эй 12")
    await until(lambda: not app.services.tasks.count())
    assert len(in_chat(app, SendMessage)) == 12
    assert not any("прерван" in text for text in dm_texts(app))


async def test_spam_into_a_closed_chat_still_stops(app: App) -> None:
    await connect(app)
    outage = Outage(app, "no peer", into_partner_chat)
    await app.owner_in_business_chat().send(".spam эй 12")
    await until(lambda: not app.services.tasks.count())
    assert outage.failed.count("SendMessage") <= 3 and "нет доступа к чату" in dm_texts(app)[-1]


@pytest.mark.parametrize(
    ("answer", "told"), [("PEER_FLOOD", "@SpamBot"), ("ALLOW_PAYMENT_REQUIRED_2", "платные сообщения")], ids=["peer flood", "paid messages"]
)
async def test_the_owner_learns_the_real_reason(app: App, answer: str, told: str) -> None:
    await connect(app)
    app.env.on(SendMessage, chat_id=PARTNER_ID).raises(TelegramBadRequest, f"Bad Request: {answer}")
    await app.owner_in_business_chat().send(".spam эй 3")
    await until(lambda: not app.services.tasks.count())
    assert told in dm_texts(app)[-1]


@pytest.mark.parametrize("command", [".spam 3 эй", ".spam эй 3"])
async def test_the_number_may_come_first(app: App, command: str) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(command)
    await until(lambda: not app.services.tasks.count())
    assert [c.text for c in in_chat(app, SendMessage)] == ["эй"] * 3


async def test_spam_without_a_number_shows_how_to_write_it(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".spam привет")
    assert "сколько раз" in dm_texts(app)[-1] and not in_chat(app, SendMessage)


# ---------------------------------------------------------------------- the AI limit
async def test_nobody_sees_typing_when_the_ai_limit_is_used_up(app: App, fake_ai: FakeFactory, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    await connect(app)
    monkeypatch.setattr(app.config, "ai_daily_requests_per_user", 1)
    monkeypatch.setattr(app.config, "free_ai_daily_requests", 1)
    for mode in (app.services.sokrat, app.services.roast_mode):
        mode.debounce = mode.cooldown = 0
    await app.owner_in_business_chat().send(".sokrat")
    partner = app.partner_in_business_chat()
    await partner.send("как дела?")
    await until(lambda: len(in_chat(app, SendMessage)) == 1)
    await until(lambda: not app.services.sokrat._states)
    typing, told = len(in_chat(app, SendChatAction)), len(dm_texts(app))
    app.services.sokrat._last_error_notice.clear()
    for _ in range(3):
        await partner.send("ау")
        await until(lambda: not app.services.sokrat._states)
        app.services.sokrat._last_error_notice.clear()  # ten minutes have passed
    assert len(in_chat(app, SendChatAction)) == typing, "the other person waits for an answer that does not come"
    assert sum("лимит ИИ" in text for text in dm_texts(app)[told:]) == 1, "once a day is enough"


# ---------------------------------------------------------------------- filters
async def test_a_burst_after_the_last_allowed_message_is_muted(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".warn 2")
    before = app.env.calls.count(DeleteBusinessMessages)
    await asyncio.gather(*(app.partner_in_business_chat().send(str(number)) for number in range(7)))
    assert app.env.calls.count(DeleteBusinessMessages) - before == 5


@pytest.mark.parametrize("command", [".antimat", ".ban казино"])
async def test_a_filter_sees_an_edited_message(app: App, command: str) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(command)
    partner = app.partner_in_business_chat()
    await partner.send("привет")
    before = app.env.calls.count(DeleteBusinessMessages)
    await partner.edit(partner.chat.messages[-1], "привет всем")
    assert app.env.calls.count(DeleteBusinessMessages) == before
    await partner.edit(partner.chat.messages[-1], "блять, казино")
    assert app.env.calls.count(DeleteBusinessMessages) == before + 1


async def test_a_mute_leaves_the_old_messages_even_when_they_are_edited(app: App) -> None:
    await connect(app)
    partner = app.partner_in_business_chat()
    await partner.send("привет")
    old = partner.chat.messages[-1]
    await app.owner_in_business_chat().send(".mute")
    before = app.env.calls.count(DeleteBusinessMessages)
    await partner.edit(old, "привет всем")
    assert app.env.calls.count(DeleteBusinessMessages) == before


# ---------------------------------------------------------------------- .bull
async def test_a_refused_bull_answer_is_not_a_crash(app: App, caplog: pytest.LogCaptureFixture) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".bull")
    app.env.on(SendMessage, chat_id=PARTNER_ID).raises(TelegramBadRequest, "Bad Request: BUSINESS_PEER_USAGE_MISSING")
    with caplog.at_level(logging.INFO):
        await app.partner_in_business_chat().send("привет")
        await asyncio.sleep(0.05)
    assert "bull" in caplog.text and not [r for r in caplog.records if r.levelno >= logging.ERROR]


# ---------------------------------------------------------------------- .anim
async def test_the_command_itself_turns_into_the_animation(app: App) -> None:
    """Telegram stops the edits of a message sent by the bot after the 20th; those of the owner's own message it does not."""
    await connect(app)
    app.services.anim.frame_seconds = dict.fromkeys(app.services.anim.frame_seconds, 0)
    owner = app.owner_in_business_chat()
    await owner.send(".anim сердце")
    command = owner.chat.messages[-1].message_id
    await finished(app)
    edits = in_chat(app, EditMessageText)
    assert {c.message_id for c in edits} == {command} and edits[-1].text == animations_dots.frames("❤")[-1]
    assert not in_chat(app, SendMessage) and not app.env.calls.count(DeleteBusinessMessages)


async def test_in_the_chat_with_the_bot_an_animation_fits_into_twenty_edits(app: App) -> None:
    await connect(app)
    app.services.anim.frame_seconds = dict.fromkeys(app.services.anim.frame_seconds, 0)
    await app.owner.send(".anim сердце")
    await finished(app)
    edits = [c for c in app.env.calls.all(EditMessageText) if c.entities and c.entities[0].type == "pre"]
    assert 10 <= len(edits) < 20 and edits[-1].text == animations_dots.frames("❤")[-1]


async def test_the_owner_is_told_why_an_animation_stands_still(app: App) -> None:
    await connect(app)
    app.services.anim.frame_seconds = dict.fromkeys(app.services.anim.frame_seconds, 0)
    outage = Outage(app, "flood", lambda method: isinstance(method, EditMessageText) and into_partner_chat(method))
    outage.make_error = lambda method: TelegramRetryAfter(method, "Too Many Requests", retry_after=295)
    await app.owner_in_business_chat().send(".anim сердце")
    await finished(app)
    assert "5 минут" in dm_texts(app)[-1]


async def test_after_a_stop_by_telegram_the_next_animations_make_fewer_edits(app: App) -> None:
    await connect(app)
    app.services.anim.frame_seconds = dict.fromkeys(app.services.anim.frame_seconds, 0)
    outage = Outage(app, "flood", lambda method: isinstance(method, EditMessageText) and into_partner_chat(method))
    await app.owner_in_business_chat().send(".anim сердце")
    await finished(app)
    outage.on = False
    app.services.dispatcher._last_use.clear()
    before = len(in_chat(app, EditMessageText))
    await app.owner_in_business_chat().send(".anim сердце")
    await finished(app)
    edits = in_chat(app, EditMessageText)[before:]
    assert 10 <= len(edits) <= 20 and edits[-1].text == animations_dots.frames("❤")[-1]
