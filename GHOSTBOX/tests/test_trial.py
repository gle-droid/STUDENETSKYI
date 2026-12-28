"""The free trial starts when the bot is connected, not when it is opened: nobody loses days before they can use it."""

from __future__ import annotations

import time

import pytest

from app.handlers.pro import pro_screen
from app.i18n import count, t
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.screens import last_menu, menu_text, text_of
from tests.test_business import connect, dm_texts, owner_user_id

DAY = 86400


async def days_left(app: App) -> float:
    return (await app.services.pro.until(await owner_user_id(app)) - time.time()) / DAY


async def test_opening_the_bot_does_not_start_the_trial(app: App) -> None:
    await app.owner.send("/start")
    assert not await app.services.pro.is_pro(await owner_user_id(app))
    assert t("ru", "pro.trial_waits", days=count("ru", "day", 3)) in menu_text(app), "but it is promised"
    await app.owner.send(".bull")
    said = dm_texts(app)[-1]
    assert "Подключи бота" in said and "закончился" not in said, "it has not even begun"


async def test_connecting_starts_it_and_says_so(app: App) -> None:
    await connect(app)
    assert 2.99 < await days_left(app) <= 3
    said = dm_texts(app)[-1]
    assert "Бот подключён" in said and "бесплатно на 3 дня" in said and "Антиудаление" in said
    await app.owner.send("/menu")
    assert "Подключи бота" not in text_of(last_menu(app))


async def test_connecting_again_gives_nothing_more(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    await app.services.settings.set(user_id, "pro.until", 1)
    owner = app.owner_in_business_chat()
    await owner.disable_business_connection()
    await owner.enable_business_connection()
    assert not await app.services.pro.is_pro(user_id)
    assert "бесплатно на" not in dm_texts(app)[-1]
    await app.owner.send(".bull")
    assert "Пробный период закончился" in dm_texts(app)[-1]


async def test_someone_connected_before_the_first_start_has_it_too(app: App) -> None:
    await app.owner_in_business_chat().enable_business_connection()
    await app.owner.send("/start")
    assert 2.99 < await days_left(app) <= 3 and OWNER_ID not in app.config.admin_ids


async def test_the_pro_section_tells_about_the_waiting_trial(app: App) -> None:
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    assert user is not None
    assert "Подключи бота" in (await pro_screen(app.services, app.env.bot, user, "ru")).text


async def test_an_invitation_is_rewarded_when_the_friend_connects(app: App) -> None:
    await app.partner.send("/start")
    inviter = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert inviter is not None
    await app.owner.send(f"/start ref_{inviter.id}")
    assert not await app.services.pro.is_pro(inviter.id), "opening the bot is not enough"
    await connect(app)
    bonus = app.config.ref_bonus_days
    assert 2.99 + bonus < await days_left(app) <= 3 + bonus
    assert await app.services.pro.is_pro(inviter.id)


async def test_the_days_of_a_code_are_not_lost_and_the_trial_comes_on_top(app: App) -> None:
    await app.services.growth.create_code("TIKTOK", 7, 100)
    await app.owner.send("/start code_TIKTOK")
    assert 6.99 < await days_left(app) <= 7, "the code works at once"
    await connect(app)
    assert 9.99 < await days_left(app) <= 10


async def test_without_the_channel_the_trial_waits_for_the_subscription(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    subscribed: set[int] = set()

    async def allows(telegram_id: int, ask_again: bool = False) -> bool:
        return telegram_id in subscribed

    monkeypatch.setattr(app.services.channel, "allows", allows)
    await app.owner_in_business_chat().enable_business_connection()
    user_id = await owner_user_id(app)
    assert not await app.services.pro.is_pro(user_id)
    subscribed.add(OWNER_ID)
    assert await app.services.pro.has_access(user_id, OWNER_ID)
    assert 2.99 < await days_left(app) <= 3
