"""Promo codes: the admin makes them, anybody can use each of them once for days of Pro."""

from __future__ import annotations

import asyncio
import time
from urllib.parse import unquote

import pytest
from sqlalchemy.exc import OperationalError

from app.database.models import User
from app.services.growth_service import WRONG_CODES
from tests.conftest import MEMBER_ID, OWNER_ID, PARTNER_ID, App
from tests.crawler import press
from tests.screens import button, buttons_of, last_menu, text_of
from tests.test_money import people, saving_days_fails

DAY = 86400


@pytest.fixture
def trial_from_start() -> bool:
    return True


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"admin_ids": [OWNER_ID]}


def last(app: App, chat_id: int) -> str:
    return text_of(app.env.chat(chat_id).messages[-1])


def written(app: App, chat_id: int) -> str:
    return "\n".join(text_of(message) for message in app.env.chat(chat_id).messages if message.from_user.is_bot)


async def until(app: App, user: User) -> int:
    return await app.services.pro.until(user.id)


async def make(app: App, text: str) -> None:
    """The way the admin does it."""
    await app.owner.send("/admin")
    await press(app, OWNER_ID, last_menu(app), "n:admin_codes")
    await press(app, OWNER_ID, last_menu(app), "n:admin_code_new")
    await app.owner.send(text)


async def enter(app: App, text: str) -> None:
    """The way everybody else does it."""
    await app.partner.send("/pro")
    await press(app, PARTNER_ID, last_menu(app, PARTNER_ID), "n:code")
    await app.partner.send(text)


async def test_the_admin_makes_a_code_and_a_person_gets_the_days(app: App) -> None:
    _, friend = await people(app)
    before = await until(app, friend)
    await make(app, "ёлка 7 100")
    card = last_menu(app)
    assert "ЁЛКА" in text_of(card) and "7 дней" in text_of(card) and "0 из 100" in text_of(card)

    await enter(app, " Ёлка ")
    assert await until(app, friend) == before + 7 * DAY
    assert "+7 дней" in written(app, PARTNER_ID)
    await app.owner.send("/admin")
    await press(app, OWNER_ID, last_menu(app), "n:admin_codes")
    assert "1 из 100" in text_of(last_menu(app))


async def test_a_code_works_once_for_a_person_even_after_a_wipe_and_a_reset(app: App) -> None:
    _, friend = await people(app)
    growth = app.services.growth
    await growth.create_code("NEWYEAR", 5, 100)
    assert (await growth.use_code(friend, "newyear")).status == "ok"
    had = await until(app, friend)
    assert (await growth.use_code(friend, "NEWYEAR")).status == "already"
    await app.services.settings.reset(friend.id)
    assert (await growth.use_code(friend, "NEWYEAR")).status == "already"
    await app.services.privacy.wipe_user(friend.id)
    await app.partner.send("/start")
    again = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert again is not None and (await growth.use_code(again, "NEWYEAR")).status == "already"
    assert await until(app, again) == had


async def test_a_code_ends_after_so_many_people(app: App) -> None:
    owner, friend = await people(app)
    growth = app.services.growth
    await growth.create_code("ONE", 5, 1)
    results = await asyncio.gather(growth.use_code(owner, "ONE"), growth.use_code(friend, "ONE"))
    assert sorted(result.status for result in results) == ["ended", "ok"]


async def test_one_person_many_times_at_once_counts_once(app: App) -> None:
    _, friend = await people(app)
    growth, before = app.services.growth, await until(app, friend)
    await growth.create_code("FAST", 5, 100)
    results = await asyncio.gather(*(growth.use_code(friend, "FAST") for _ in range(6)))
    assert sorted(result.status for result in results) == ["already"] * 5 + ["ok"]
    assert await until(app, friend) == before + 5 * DAY


async def test_a_code_is_not_used_up_when_the_days_cannot_be_saved(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    _, friend = await people(app)
    growth, before = app.services.growth, await until(app, friend)
    await growth.create_code("DISK", 5, 1)
    with monkeypatch.context() as patched:
        saving_days_fails(patched, friend.id)
        with pytest.raises(OperationalError):
            await growth.use_code(friend, "DISK")
    assert (await growth.use_code(friend, "DISK")).status == "ok"
    assert await until(app, friend) == before + 5 * DAY


async def test_a_new_person_gets_the_trial_and_the_days_of_the_link(app: App) -> None:
    await app.owner.send("/start")
    await make(app, "TIKTOK 3 50")
    share = next(b.url for b in buttons_of(last_menu(app)) if b.url)
    assert "start=code_TIKTOK" in unquote(share)
    member = app.env.user(MEMBER_ID)
    app.env.add_private_chat(MEMBER_ID)
    await member.send("/start code_TIKTOK")
    user = await app.services.users.get_by_telegram_id(MEMBER_ID)
    assert user is not None
    days = app.config.pro_trial_days + 3
    assert days * DAY - 60 < await until(app, user) - time.time() <= days * DAY


async def test_a_wrong_code_can_be_typed_again_but_not_guessed(app: App) -> None:
    _, friend = await people(app)
    before = await until(app, friend)
    await app.services.growth.create_code("SECRET", 5, 100)
    await enter(app, "SECRETT")
    assert "нет" in last(app, PARTNER_ID) and "/cancel" in last(app, PARTNER_ID)
    await app.partner.send("SECRET")
    assert await until(app, friend) == before + 5 * DAY, "the bot still waited for a code"

    await app.services.growth.create_code("OTHER", 5, 100)
    statuses = [(await app.services.growth.use_code(friend, f"GUESS{n}")).status for n in range(WRONG_CODES + 1)]
    assert statuses[0] == "not_found" and statuses[-1] == "too_many"
    assert (await app.services.growth.use_code(friend, "OTHER")).status == "too_many"


@pytest.mark.parametrize(
    "text", ["", "ЁЛКА", "ЁЛКА 7", "ЁЛКА 0 10", "ЁЛКА 7 0", "ЁЛКА 999 10", "Ё 7 10", "Ё<b>К 7 10", "НОВЫЙ ГОД 7 10", "7 10"]
)
async def test_a_code_that_cannot_be_made_is_explained(app: App, text: str) -> None:
    await app.owner.send("/start")
    await make(app, text or ".")
    assert "/cancel" in last(app, OWNER_ID)
    assert await app.services.growth.codes() == []
    await app.owner.send("ЁЛКА 7 10")
    assert [code.code for code in await app.services.growth.codes()] == ["ЁЛКА"], "the bot still waited"


async def test_the_same_code_is_not_made_twice_and_can_be_deleted(app: App) -> None:
    _, friend = await people(app)
    await make(app, "SALE 7 10")
    await make(app, "sale 30 10")
    assert "уже есть" in last(app, OWNER_ID)
    await app.owner.send("/admin")
    await press(app, OWNER_ID, last_menu(app), "n:admin_codes")
    await app.owner.click(button(last_menu(app), "SALE"), message=last_menu(app))
    await app.owner.click(button(last_menu(app), "Удалить"), message=last_menu(app))
    assert len(await app.services.growth.codes()) == 1, "asked first"
    await app.owner.click(button(last_menu(app), "Удалить"), message=last_menu(app))
    assert await app.services.growth.codes() == []
    assert (await app.services.growth.use_code(friend, "SALE")).status == "not_found"


@pytest.mark.parametrize(
    "typed",
    ["тест", "Т\u0415ST", "TEST 1 5", "«TEST»", "`test`", "TEST.", "TE ST", "https://t.me/ghostbox_test_bot?start=code_TEST"],
)
async def test_a_code_is_found_however_it_is_typed(app: App, typed: str) -> None:
    _, friend = await people(app)
    before = await until(app, friend)
    await app.services.growth.create_code("TEST", 1, 5)
    await enter(app, typed)
    assert await until(app, friend) == before + DAY, last(app, PARTNER_ID)


async def test_codes_that_look_or_sound_the_same_are_one_code(app: App) -> None:
    _, friend = await people(app)
    growth = app.services.growth
    assert await growth.create_code("ТЕСТ", 1, 5) is not None  # Cyrillic
    assert await growth.create_code("TEST", 30, 5) is None
    assert (await growth.use_code(friend, "test")).status == "ok"
    assert (await growth.use_code(friend, "тест")).status == "already"
    assert (await growth.use_code(friend, "TEXT")).status == "not_found"


async def test_what_was_not_found_is_named_and_the_admin_is_told_where_to_make_it(app: App) -> None:
    await people(app)
    await enter(app, "gho<st 5")
    assert "GHO&lt;ST" not in last(app, PARTNER_ID) and "GHO<ST" in last(app, PARTNER_ID)
    assert "/admin" not in last(app, PARTNER_ID)
    await app.owner.send("/pro")
    await press(app, OWNER_ID, last_menu(app), "n:code")
    await app.owner.send("TEST 1 5")
    assert "/admin" in last(app, OWNER_ID)


async def test_nobody_else_makes_sees_or_deletes_codes(app: App) -> None:
    await people(app)
    code = await app.services.growth.create_code("HIDDEN", 7, 10)
    assert code is not None
    await app.partner.send("/menu")
    menu = last_menu(app, PARTNER_ID)
    for data in ("n:admin_codes", "n:admin_code_new", f"pc:show:{code.id}", f"pc:delete:{code.id}", f"pc:delete_yes:{code.id}"):
        await press(app, PARTNER_ID, menu, data)
        await app.partner.send("MINE 365 1000")
    assert [item.code for item in await app.services.growth.codes()] == ["HIDDEN"]
    assert "HIDDEN" not in written(app, PARTNER_ID)


async def test_a_code_made_anew_with_other_letters_is_the_same_code(app: App) -> None:
    await app.partner.send("/start")
    friend = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert friend is not None
    growth = app.services.growth
    for spelling, status in (("ТЕСТ", "ok"), ("TEST", "already"), ("ТЕСТ", "already"), ("OTHER", "ok")):  # the first is Cyrillic
        code = await growth.create_code(spelling, 5, 100)
        assert code is not None and (await growth.use_code(friend, spelling)).status == status
        await growth.delete_code(code.id)
