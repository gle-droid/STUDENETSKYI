"""Questions the bot asks in the DM ("send the time zone", "send your answer") and how people leave them."""

from __future__ import annotations

import time

import pytest
from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import SendMessage

from app.integrations.telegram import FloodWaitTooLong, call_with_retry
from app.middlewares.context import ThrottleMiddleware
from app.utils.validators import find_timezone
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.crawler import press
from tests.screens import last_menu
from tests.test_business import connect, dm_texts, owner_user_id


async def timezone_of(app: App) -> str:
    return str((await app.services.settings.prefs(await owner_user_id(app))).get("timezone"))


async def open_menu(app: App):  # type: ignore[no-untyped-def]
    await app.owner.send("/menu")
    return last_menu(app)


async def test_timezone_is_chosen_with_a_button_or_by_city(app: App) -> None:
    menu = await open_menu(app)
    await press(app, OWNER_ID, menu, "s:tz:")
    await press(app, OWNER_ID, menu, "s:tz:Asia/Almaty")
    assert await timezone_of(app) == "Asia/Almaty"
    await app.owner.send("Lisbon")
    assert await timezone_of(app) == "Asia/Almaty", "the button has answered the question already"
    await press(app, OWNER_ID, menu, "s:tz:")
    await app.owner.send("Урюпинск")
    assert "Не знаю такой" in dm_texts(app)[-1]
    await app.owner.send("new york")
    assert await timezone_of(app) == "America/New_York"


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Europe/Kyiv", "Europe/Kyiv"), ("europe/kyiv", "Europe/Kyiv"), (" Kyiv ", "Europe/Kyiv"), ("NEW YORK", "America/New_York"),
        ("UTC", "UTC"), ("", None), ("Europe", None), ("../../etc/passwd", None), ("x" * 5000, None), ("\x00", None), ("Київ", None),
    ],
)  # fmt: skip
def test_find_timezone(text: str, name: str | None) -> None:
    assert find_timezone(text) == name


@pytest.mark.parametrize("way_out", ["button", "/help", "/settings", "/unknown", ".help", "/cancel"])
@pytest.mark.parametrize("question", ["s:tz:", "ai:model:", f"ar:custom:{PARTNER_ID}:all:1"])
async def test_leaving_a_question(app: App, question: str, way_out: str) -> None:
    """After any other button or command the next text is an ordinary message, not the answer."""
    menu = await open_menu(app)
    await press(app, OWNER_ID, menu, question)
    if way_out == "button":
        await press(app, OWNER_ID, menu, "n:help")
    else:
        await app.owner.send(way_out)
        if way_out == ".help":
            assert dm_texts(app)[-1].startswith("Все команды"), "the command works although a question was open"
    before = await timezone_of(app)
    await app.owner.send("Lisbon")
    assert await timezone_of(app) == before
    assert dm_texts(app)[-1].startswith("Я понимаю команды через точку"), dm_texts(app)[-1]


async def ghost_copy(app: App):  # type: ignore[no-untyped-def]
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    await app.owner_in_business_chat().send(".ghost")
    await app.partner_in_business_chat().send("ты где")
    return app.owner_dm().messages[-1], app.partner_in_business_chat().chat.messages[-1]


async def test_answer_goes_to_the_chat_only_while_the_question_is_open(app: App) -> None:
    copy, message = await ghost_copy(app)
    chat = app.partner_in_business_chat().chat
    await press(app, OWNER_ID, copy, f"gh:reply:{PARTNER_ID}:{message.message_id}")
    await press(app, OWNER_ID, copy, f"gh:read:{PARTNER_ID}:{message.message_id}")
    await app.owner.send("еду")
    assert chat.messages[-1].text == "еду", "reading the message in between changes nothing"
    await press(app, OWNER_ID, copy, f"gh:reply:{PARTNER_ID}:{message.message_id}")
    await press(app, OWNER_ID, await open_menu(app), "n:settings")
    await app.owner.send("заметка для себя")
    assert chat.messages[-1].text == "еду", "the user went elsewhere: this text is not for the partner"


async def test_double_press_is_harmless(app: App) -> None:
    copy, message = await ghost_copy(app)
    await press(app, OWNER_ID, copy, f"gh:reply:{PARTNER_ID}:{message.message_id}")
    prompt = app.owner_dm().messages[-1]
    for _ in range(2):
        answers = await press(app, OWNER_ID, prompt, f"gh:cancel:{PARTNER_ID}:{message.message_id}")
        assert len(answers) == 1 and not answers[0].show_alert
    await app.owner.send(".sound clear")


async def test_throttle_speaks_the_language_of_the_user(app: App) -> None:
    middleware = ThrottleMiddleware(limit=0, window=60)
    app.owner.user.language_code = "en-GB"
    app.env.dispatcher.message.middleware(middleware)
    try:
        await app.owner.send("привет")
        assert app.env.calls.last(SendMessage).text == "⏳ Too fast. Wait a moment."
    finally:
        app.env.dispatcher.message.middleware.unregister(middleware)


async def test_resetting_settings_keeps_what_the_user_made_or_paid_for(app: App) -> None:
    menu = await open_menu(app)
    user_id = await owner_user_id(app)
    settings = app.services.settings
    until = int(time.time()) + 999_999
    kept = {"pro.until": until, "sound.custom": ["тест\tid"], "bull.custom": ["своя"], "timezone": "Asia/Almaty", "ref.count": 3}
    for key, value in {**kept, "spam.interval": 5.0, "commands.disabled": ["echo"], "storage.enabled": True}.items():
        await settings.set(user_id, key, value)
    await press(app, OWNER_ID, menu, "s:reset:yes")
    prefs = await settings.prefs(user_id)
    assert {key: prefs.get(key) for key in kept} == kept
    assert prefs.get("spam.interval") == 0.1 and prefs.get("commands.disabled") == [] and prefs.get("storage.enabled") is False


async def test_no_waiting_after_the_last_attempt() -> None:
    calls = 0

    async def flood() -> None:
        nonlocal calls
        calls += 1
        raise TelegramRetryAfter(method=SendMessage(chat_id=1, text="x"), message="Too Many Requests", retry_after=1)

    started = time.monotonic()
    with pytest.raises(FloodWaitTooLong):
        await call_with_retry(flood, attempts=1, limiter=None)
    assert calls == 1 and time.monotonic() - started < 0.5
