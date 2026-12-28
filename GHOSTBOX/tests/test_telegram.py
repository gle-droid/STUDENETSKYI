"""Sending primitives: Telegram's limits are respected, short troubles are retried, long ones are reported."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramEntityTooLarge,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.methods import SendDocument, SendMessage, SendRichMessage

from app.integrations import telegram
from app.integrations.telegram import FloodWaitTooLong, RateLimiter, call_with_retry, notify_user, send_file
from tests.conftest import OWNER_ID, App
from tests.screens import is_menu

METHOD = SendMessage(chat_id=1, text="x")


class Call:
    """A Bot API call that fails with the given errors one after another, then succeeds."""

    def __init__(self, *errors: Exception) -> None:
        self.errors = list(errors)
        self.times: list[float] = []

    async def __call__(self) -> str:
        self.times.append(time.monotonic())
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


def flood(seconds: int) -> TelegramRetryAfter:
    return TelegramRetryAfter(method=METHOD, message="Too Many Requests", retry_after=seconds)


async def test_limiter_keeps_the_pace() -> None:
    limiter = RateLimiter(rate=50, burst=5)
    started = time.monotonic()
    await asyncio.gather(*(limiter.acquire() for _ in range(25)))
    assert 0.35 <= time.monotonic() - started < 1.5, "5 at once, the other 20 at 50 per second"


def test_the_bot_stays_under_the_limit_of_telegram() -> None:
    """Telegram allows about 30 messages a second for the whole bot. Read from the source: the tests speed it up."""
    source = open(telegram.__file__, encoding="utf-8").read()
    assert "GLOBAL_LIMITER = RateLimiter(rate=25.0, burst=25)" in source


async def test_menus_and_answers_wait_for_their_turn_too(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """A crowd that opens the menu must not push the bot over the limit: Telegram would refuse everybody."""
    turns = 0

    async def acquire(_: RateLimiter) -> None:
        nonlocal turns
        turns += 1

    await app.owner.send("/menu")  # with the first menu comes the hint about /simple
    monkeypatch.setattr(RateLimiter, "acquire", acquire)
    await app.owner.send("/menu")
    assert turns == 1
    await app.owner.send("/cancel")
    assert turns == 2
    await notify_user(app.env.bot, OWNER_ID, "привет")
    assert turns == 3, "one message takes one turn"


async def test_a_short_flood_wait_is_not_shown_to_people(app: App) -> None:
    app.env.on(SendRichMessage).raises(flood(0), times=1)
    await app.owner.send("/menu")
    assert [is_menu(m) for m in app.owner_dm().messages if m.from_user.is_bot] == [True, False], "the menu and the hint about /simple"


async def test_flood_wait_is_respected(caplog: pytest.LogCaptureFixture) -> None:
    call = Call(flood(1))
    assert await call_with_retry(call, limiter=None) == "ok"
    assert f"FloodWait 1s on {type(METHOD).__name__}" in caplog.text, "the log says what was slowed down"
    assert call.times[1] - call.times[0] >= 1, "not earlier than Telegram allowed"


async def test_long_flood_wait_is_not_waited_for() -> None:
    call = Call(flood(3600))
    with pytest.raises(FloodWaitTooLong) as error:
        await call_with_retry(call, max_flood_wait=60, limiter=None)
    assert error.value.retry_after == 3600 and len(call.times) == 1


@pytest.mark.parametrize("error", [TelegramNetworkError, TelegramServerError])
async def test_short_troubles_are_retried_and_long_ones_reported(error: type) -> None:
    call = Call(*[error(method=METHOD, message="Bad Gateway")] * 2)
    assert await call_with_retry(call, limiter=None) == "ok" and len(call.times) == 3
    call = Call(*[error(method=METHOD, message="Bad Gateway")] * 5)
    with pytest.raises(error):
        await call_with_retry(call, limiter=None)
    assert len(call.times) == 3


@pytest.mark.parametrize("error", [TelegramBadRequest, TelegramForbiddenError])
async def test_refusals_are_not_repeated(error: type) -> None:
    call = Call(*[error(method=METHOD, message="chat not found")] * 5)
    with pytest.raises(error):
        await call_with_retry(call, limiter=None)
    assert len(call.times) == 1


@pytest.mark.parametrize("error", [TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramServerError, flood(500)])
async def test_a_notice_that_cannot_be_delivered_breaks_nothing(app: App, error: object) -> None:
    with app.env.on(SendMessage).raises(error, "no") if isinstance(error, type) else app.env.on(SendMessage).raises(error):
        assert await notify_user(app.env.bot, OWNER_ID, "привет") is None
    assert await notify_user(app.env.bot, OWNER_ID, "привет") is not None


async def test_files_are_retried_but_not_when_they_are_too_big(app: App, tmp_path: Path) -> None:
    path = tmp_path / "archive.html"
    path.write_text("<html></html>")
    app.env.on(SendDocument).raises(TelegramNetworkError, "Request timeout error", times=2)
    message = await send_file(app.env.bot, OWNER_ID, path, "chat.html", "Архив")
    assert message.caption == "Архив" and app.env.calls.count(SendDocument) == 3
    assert app.env.calls.last(SendDocument).document.filename == "chat.html"
    with app.env.on(SendDocument).raises(TelegramEntityTooLarge, "Request Entity Too Large"), pytest.raises(TelegramEntityTooLarge):
        await send_file(app.env.bot, OWNER_ID, path, "chat.html", "Архив")
    assert app.env.calls.count(SendDocument) == 4, "the same file will never fit: no reason to send it again"
