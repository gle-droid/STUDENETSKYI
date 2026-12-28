"""The required channel: how often Telegram is asked about a person, and what happens when the check itself does not work."""

from __future__ import annotations

import asyncio
import time

import pytest
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.methods import GetChatMember
from aiogram.types import ChatMemberLeft, ChatMemberMember, User

from tests.conftest import MEMBER_ID, OWNER_ID, PARTNER_ID, App
from tests.screens import button_for, last_menu, menu_text

CHANNEL = "@ghostboxassist"


@pytest.fixture
def trial_from_start() -> bool:
    return True


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"required_channel": CHANNEL}


@pytest.fixture
def subscribers(app: App) -> set[int]:
    """People in this set are in the channel, everybody else is not."""
    people: set[int] = set()
    person = User(id=1, is_bot=False, first_name="x")
    app.env.on(GetChatMember).where(lambda m: m.user_id in people).returns(ChatMemberMember(user=person))
    app.env.on(GetChatMember).where(lambda m: m.user_id not in people).returns(ChatMemberLeft(user=person))
    return people


def asked(app: App) -> int:
    return app.env.calls.count(GetChatMember)


async def test_many_messages_of_one_person_ask_telegram_once(app: App, subscribers: set[int]) -> None:
    class SlowTelegram(BaseRequestMiddleware):
        async def __call__(self, make_request, bot, method):  # type: ignore[no-untyped-def]
            await asyncio.sleep(0.02)
            return await make_request(bot, method)

    app.env.bot.session.middleware(SlowTelegram())
    subscribers.add(OWNER_ID)
    gate = app.services.channel
    assert all(await asyncio.gather(*(gate.allows(OWNER_ID) for _ in range(20))))
    assert await gate.allows(OWNER_ID, ask_again=True)
    assert asked(app) == 1


async def test_no_is_remembered_for_messages_and_checked_again_in_the_menu(app: App, subscribers: set[int]) -> None:
    gate = app.services.channel
    assert not await gate.allows(OWNER_ID)
    assert not await gate.allows(OWNER_ID)
    assert asked(app) == 1
    subscribers.add(OWNER_ID)
    assert not await gate.allows(OWNER_ID), "a message in a chat does not ask again right away"
    assert await gate.allows(OWNER_ID, ask_again=True), "«I subscribed» works at once"
    assert await gate.allows(OWNER_ID)
    assert asked(app) == 2


async def test_a_check_that_does_not_work_lets_everyone_in_without_asking_again_and_again(app: App) -> None:
    gate = app.services.channel
    broken = app.env.on(GetChatMember).raises(TelegramBadRequest, "Bad Request: member list is inaccessible")
    for person in (OWNER_ID, PARTNER_ID, MEMBER_ID):
        assert await gate.allows(person)
        assert await gate.allows(person, ask_again=True)
    assert asked(app) == 1
    broken.cancel()

    app.env.on(GetChatMember).returns(ChatMemberLeft(user=User(id=1, is_bot=False, first_name="x")))
    gate._paused_until = 0.0  # a minute has passed
    assert not await gate.allows(PARTNER_ID), "the bot became an admin of the channel: the check works"


async def test_a_flood_wait_is_respected(app: App) -> None:
    gate = app.services.channel
    method = GetChatMember(chat_id=CHANNEL, user_id=OWNER_ID)
    app.env.on(GetChatMember).raises(TelegramRetryAfter(method, "Too Many Requests", retry_after=300))
    assert await gate.allows(OWNER_ID)
    assert gate._paused_until - time.monotonic() > 290


async def test_a_person_telegram_does_not_know_does_not_open_the_bot_for_others(app: App) -> None:
    gate = app.services.channel
    app.env.on(GetChatMember, user_id=MEMBER_ID).raises(TelegramBadRequest, "Bad Request: PARTICIPANT_ID_INVALID")
    app.env.on(GetChatMember, user_id=PARTNER_ID).returns(ChatMemberLeft(user=User(id=1, is_bot=False, first_name="x")))
    assert await gate.allows(MEMBER_ID)
    assert not await gate.allows(PARTNER_ID)


async def test_leaving_the_channel_does_not_take_away_the_right_to_delete_ones_data(app: App, subscribers: set[int]) -> None:
    subscribers.add(PARTNER_ID)
    await app.partner.send("/start")
    user = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert user is not None
    await app.services.settings.set(user.id, "bull.custom", ["моё"])
    subscribers.clear()
    app.services.channel._answers.clear()

    await app.partner.send("/menu")
    for data in ("s:wipe:", "s:wipe:yes"):
        screen = last_menu(app, PARTNER_ID)
        await app.partner.click(button_for(screen, data), message=screen)
    after = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert after is None or after.first_name is None
    assert after is None or not (await app.services.settings.prefs(after.id)).get("bull.custom")

    await app.partner.send(".bull")
    assert "Подпишись" in menu_text(app, PARTNER_ID), "everything else still needs the subscription"


async def test_the_link_of_a_promo_code_waits_for_the_subscription(app: App, subscribers: set[int]) -> None:
    """A new person came by the link, was asked to subscribe first, and the code was forgotten."""
    await app.services.growth.create_code("TIKTOK", 7, 100)
    await app.owner.send("/start code_TIKTOK")
    subscribers.add(OWNER_ID)
    await app.owner.click(button_for(last_menu(app), "n:sub_check"), message=last_menu(app))
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    assert user is not None
    days = (await app.services.pro.until(user.id) - time.time()) / 86400
    assert round(days) == app.config.pro_trial_days + 7


async def test_whoever_connects_before_subscribing_is_told_what_is_left(app: App, subscribers: set[int]) -> None:
    """One in five new people connected the bot, read that all was ready, and never got the trial."""
    await app.owner_in_business_chat().enable_business_connection()
    said = [m for m in app.env.chat(OWNER_ID).messages if "Бот подключён" in (m.text or "")][-1]
    assert "подпишись на канал" in (said.text or "").lower() and "бесплатны 3 дня" in (said.text or "")
    assert said.reply_markup is not None
    assert any(b.url == app.services.channel.url for row in said.reply_markup.inline_keyboard for b in row)
    check = next(b for row in said.reply_markup.inline_keyboard for b in row if b.callback_data == "n:sub_check")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    assert user is not None and not await app.services.pro.is_pro(user.id)

    subscribers.add(OWNER_ID)
    await app.owner.click(check, message=said)
    assert await app.services.pro.is_pro(user.id)
    assert "бесплатно на 3 дня" in menu_text(app, OWNER_ID)
