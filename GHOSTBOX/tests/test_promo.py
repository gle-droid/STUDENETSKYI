"""1+1: every plan and gift gives twice its time for the same price while the promotion is on."""

from __future__ import annotations

import time
from datetime import UTC, date, datetime

import pytest
from aiogram.methods import AnswerPreCheckoutQuery

from app.handlers.pro import gift_screen, pro_screen
from app.i18n import t
from app.services.pro_service import discount, gift_plans, plan_for, plans
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.test_money import checkout

DAY = 86400
FAR = date(2999, 1, 1)


@pytest.fixture
def promo(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app.config, "pro_promo_until", FAR)


def test_twice_the_time_for_the_same_price(app: App, promo: None) -> None:
    offered = [*plans(app.config), *gift_plans(app.config)]
    assert [plan.days for plan in offered] == [60, 180, 360, 730] * 2
    assert [plan.total_months for plan in offered] == [2, 6, 12, 24] * 2
    assert [plan.price for plan in plans(app.config)] == [99, 269, 499, 899]
    assert [discount(app.config, plan) for plan in plans(app.config)] == [0, 9, 16, 24]


def test_a_payment_keeps_its_meaning_when_the_promotion_is_switched(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """The restore of lost payments reads the days from the payload long after."""
    for on in (True, False):
        monkeypatch.setattr(app.config, "pro_promo_until", FAR if on else None)
        assert [plan_for(app.config, p).days for p in ("ghostbox_pro", "ghostbox_pro_x2", "gift_ghostbox_pro_12m_x2")] == [30, 60, 730]


async def test_the_screens_say_it(app: App, promo: None) -> None:
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    for screen in (await pro_screen(app.services, app.env.bot, user, "ru"), await gift_screen(app.services, app.env.bot, user, "ru")):
        assert t("ru", "pro.promo", until="01.01.2999") in screen.text
        labels = [b.text for row in screen.keyboard("ru").inline_keyboard for b in row if b.url]
        assert labels[:2] == ["1 + 1 месяц — 99 ⭐", "3 + 3 месяца — 269 ⭐ · −9%"]


async def test_paying_gives_both_months(app: App, promo: None) -> None:
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    before = await app.services.pro.until(user.id)
    await app.owner.pay("ghostbox_pro_x2", total_amount=99)
    assert await app.services.pro.until(user.id) == before + 60 * DAY


async def test_a_gift_gives_both_months(app: App, promo: None) -> None:
    await app.owner.send("/start")
    await app.partner.send("/start")
    await app.partner.pay("gift_ghostbox_pro_x2", total_amount=99)
    buyer = await app.services.users.get_by_telegram_id(PARTNER_ID)
    ((link, months),) = await app.services.growth.unopened_gifts(buyer.id)
    assert months == 2
    await app.owner.send(f"/start {link.split('start=')[1]}")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    assert await app.services.pro.until(user.id) >= int(time.time()) + 60 * DAY


async def test_a_button_from_before_the_switch_is_refused_before_any_money_is_taken(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    for on, sold in ((True, "ghostbox_pro_x2"), (False, "ghostbox_pro")):
        monkeypatch.setattr(app.config, "pro_promo_until", FAR if on else None)
        for payload in ("ghostbox_pro", "ghostbox_pro_x2"):
            await app.env.feed(checkout(PARTNER_ID, "ru", payload, 99))
            assert app.env.calls.last(AnswerPreCheckoutQuery).ok is (payload == sold)


@pytest.mark.parametrize(("now", "on"), [("2027-01-01T21:59", True), ("2027-01-01T22:01", False)])
def test_the_promotion_ends_by_itself_at_midnight_in_kyiv(app: App, monkeypatch: pytest.MonkeyPatch, now: str, on: bool) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[no-untyped-def]
            return datetime.fromisoformat(now).replace(tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr("app.services.pro_service.datetime", Clock)
    monkeypatch.setattr(app.config, "pro_promo_until", date(2027, 1, 1))
    assert plans(app.config)[0].days == (60 if on else 30)
