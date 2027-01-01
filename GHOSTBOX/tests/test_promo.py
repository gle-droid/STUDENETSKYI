"""1+1: every plan and gift gives twice its time for the same price while the promotion is on."""

from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from aiogram.methods import AnswerPreCheckoutQuery, SendMessage
from aiogram.types import Message
from sqlalchemy import update

from app.database.models import BusinessConnection, User
from app.handlers.pro import gift_screen, pro_screen
from app.i18n import t
from app.services.pro_service import discount, gift_plans, plan_for, plans
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.crawler import press
from tests.screens import menu_text
from tests.test_business import connect
from tests.test_money import checkout
from tests.test_outage import Outage

DAY = 86400
FAR = date(2999, 1, 1)


@pytest.fixture
def trial_from_start() -> bool:
    return True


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


@pytest.fixture
async def settled(app: App, promo: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two people who came long ago; it is day."""
    await app.owner.send("/start")
    await app.partner.send("/start")
    monkeypatch.setattr("app.services.promo_service.SETTLED", timedelta(days=-1))
    monkeypatch.setattr("app.services.promo_service.DAYTIME", range(24))


def news(app: App, chat_id: int) -> list[Message]:
    return [message for message in app.env.chat(chat_id).messages if "Акция 1+1 в GHOSTBOX" in (message.text or "")]


async def test_everybody_is_told_once(app: App, settled: None) -> None:
    assert await app.services.promo.tell(app.env.bot) == 2
    assert await app.services.promo.tell(app.env.bot) == 0
    (message,) = news(app, PARTNER_ID)
    assert "01.01.2999" in (message.text or "")
    await press(app, PARTNER_ID, message, "n:pro")
    assert "платишь за один срок, получаешь два. По 01.01.2999" in menu_text(app, PARTNER_ID)


async def test_no_more_promotions(app: App, settled: None, monkeypatch: pytest.MonkeyPatch) -> None:
    await app.services.promo.tell(app.env.bot)
    await press(app, PARTNER_ID, news(app, PARTNER_ID)[0], "n:promo_off")
    assert t("ru", "promo.off_done") in [message.text for message in app.env.chat(PARTNER_ID).messages]
    monkeypatch.setattr(app.config, "pro_promo_until", date(2999, 2, 1))  # the next promotion
    assert await app.services.promo.tell(app.env.bot) == 1
    assert (len(news(app, OWNER_ID)), len(news(app, PARTNER_ID))) == (2, 0)
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    await app.services.settings.reset(partner.id)
    await app.services.privacy.wipe_user(partner.id)
    assert await app.services.promo.tell(app.env.bot) == 0, "the choice outlives a reset and a wipe"


async def test_nobody_is_told_at_night_too_early_or_without_a_promotion(app: App, settled: None, monkeypatch: pytest.MonkeyPatch) -> None:
    for target, name, value in (
        ("app.services.promo_service", "DAYTIME", range(0)),
        ("app.services.promo_service", "SETTLED", timedelta(days=1)),
        (None, "pro_promo_until", None),
    ):
        with monkeypatch.context() as patched:
            if target:
                patched.setattr(f"{target}.{name}", value)
            else:
                patched.setattr(app.config, name, value)
            assert await app.services.promo.tell(app.env.bot) == 0


async def test_an_outage_and_a_block_lose_and_repeat_nothing(app: App, settled: None) -> None:
    outage = Outage(app, "network", lambda method: isinstance(method, SendMessage))
    assert await app.services.promo.tell(app.env.bot) == 0
    outage.on = False
    with app.env.blocked(chat_id=OWNER_ID):
        assert await app.services.promo.tell(app.env.bot) == 1
    assert await app.services.promo.tell(app.env.bot) == 0


# ------------------------------------------------------------------ the last call, on the day before the last one
def at(monkeypatch: pytest.MonkeyPatch, kyiv: str) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[no-untyped-def]
            return datetime.fromisoformat(kyiv).replace(tzinfo=ZoneInfo("Europe/Kyiv")).astimezone(tz)

    monkeypatch.setattr("app.services.promo_service.datetime", Clock)
    monkeypatch.setattr("app.services.pro_service.datetime", Clock)


@pytest.fixture
async def two_people(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app.config, "pro_promo_until", date(2027, 1, 1))
    await app.owner.send("/start")
    await app.partner.send("/start")
    async with app.services.db.session() as s:
        await s.execute(update(User).values(created_at=datetime(2026, 12, 30, tzinfo=UTC)))


def calls(app: App, chat_id: int) -> list[Message]:
    return [message for message in app.env.chat(chat_id).messages if "Акция 1+1 заканчивается завтра" in (message.text or "")]


async def test_the_last_call_comes_once_at_six(app: App, two_people: None, monkeypatch: pytest.MonkeyPatch) -> None:
    promo = app.services.promo
    for wrong in ("2026-12-30T18:00", "2026-12-31T17:59", "2026-12-31T21:00", "2027-01-01T18:00"):
        at(monkeypatch, wrong)
        assert await promo.last_call(app.env.bot) == 0, wrong
    with monkeypatch.context() as another:
        another.setattr(app.config, "pro_promo_until", date(2027, 3, 1))
        at(another, "2027-02-28T18:00")
        assert await promo.last_call(app.env.bot) == 0, "the text is about January 1"
    at(monkeypatch, "2026-12-31T17:50")
    assert await promo.tell(app.env.bot) == 0, "not two messages on one day"
    at(monkeypatch, "2026-12-31T18:00")
    assert await promo.last_call(app.env.bot) == 2
    await app.restart()
    assert await app.services.promo.last_call(app.env.bot) == 0
    (message,) = calls(app, PARTNER_ID)
    for words in (
        "99 ⭐: 2 месяца",
        "269 ⭐: 6 месяцев",
        "499 ⭐: год",
        "899 ⭐: 2 года",
        ".nodelete",
        "1 января включительно",
        "С наступающим",
    ):
        assert words in (message.text or "")
    at(monkeypatch, "2027-01-01T12:00")
    assert await app.services.promo.tell(app.env.bot) == 0, "and the ordinary news does not follow"
    await press(app, PARTNER_ID, message, "n:pro")


async def test_the_last_call_respects_a_refusal_and_newcomers(app: App, two_people: None, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    await app.services.settings.set(partner.id, "promo.off", True)
    async with app.services.db.session() as s:
        came = datetime(2026, 12, 31, 16, 30, tzinfo=UTC)  # after six in Kyiv: they have just seen the promotion
        await s.execute(update(User).where(User.id == owner.id).values(created_at=came))
    at(monkeypatch, "2026-12-31T19:00")
    assert await app.services.promo.last_call(app.env.bot) == 0


async def test_the_last_call_goes_on_after_an_outage(app: App, two_people: None, monkeypatch: pytest.MonkeyPatch) -> None:
    at(monkeypatch, "2026-12-31T18:00")
    outage = Outage(app, "network", lambda method: isinstance(method, SendMessage))
    assert await app.services.promo.last_call(app.env.bot) == 0
    outage.on = False
    with app.env.blocked(chat_id=OWNER_ID):
        assert await app.services.promo.last_call(app.env.bot) == 1
    assert await app.services.promo.last_call(app.env.bot) == 0


# ------------------------------------------------------------------ to those who have never connected the bot, on January 1
def invitations(app: App, chat_id: int) -> list[Message]:
    return [
        message for message in app.env.chat(chat_id).messages if "не подключён" in (message.text or "") and ".pikmi" in (message.text or "")
    ]


@pytest.fixture
async def not_connected(app: App, two_people: None) -> None:
    """As in life: the free days have not begun for who has not connected the bot."""
    for telegram_id in (OWNER_ID, PARTNER_ID):
        user = await app.services.users.get_by_telegram_id(telegram_id)
        await app.services.settings.set(user.id, "pro.trial_used", False)


async def test_who_never_connected_the_bot_is_told_once_at_three(app: App, not_connected: None, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)  # the owner has
    for wrong in ("2026-12-31T15:00", "2027-01-01T14:59", "2027-01-01T18:00", "2027-01-02T15:00"):
        at(monkeypatch, wrong)
        assert await app.services.promo.invite(app.env.bot) == 0, wrong
    at(monkeypatch, "2027-01-01T15:00")
    assert await app.services.promo.invite(app.env.bot) == 1
    await app.restart()
    assert await app.services.promo.invite(app.env.bot) == 0
    assert not invitations(app, OWNER_ID)
    (message,) = invitations(app, PARTNER_ID)
    assert "@ghostbox_test_bot" in (message.text or "") and "3 дня" in (message.text or "")
    await press(app, PARTNER_ID, message, "n:biz_howto")


async def test_who_disconnected_the_bot_is_left_alone(app: App, not_connected: None, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    async with app.services.db.session() as s:
        await s.execute(update(BusinessConnection).values(is_enabled=False))
    at(monkeypatch, "2027-01-01T15:00")
    assert await app.services.promo.invite(app.env.bot) == 1
    assert not invitations(app, OWNER_ID)


async def test_no_invitation_after_a_refusal_for_newcomers_and_without_a_trial(
    app: App, not_connected: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    await app.services.settings.set(partner.id, "promo.off", True)
    at(monkeypatch, "2027-01-01T15:00")
    with monkeypatch.context() as without:
        without.setattr(app.config, "pro_trial_days", 0)
        assert await app.services.promo.invite(app.env.bot) == 0, "nothing would be free"
    await app.services.settings.set(owner.id, "pro.trial_used", True)
    assert await app.services.promo.invite(app.env.bot) == 0, "the free days are over for this person"
    await app.services.settings.set(owner.id, "pro.trial_used", False)
    async with app.services.db.session() as s:
        await s.execute(update(User).where(User.id == owner.id).values(created_at=datetime(2026, 12, 31, 14, tzinfo=UTC)))
    assert await app.services.promo.invite(app.env.bot) == 0, "came less than a day ago"
    async with app.services.db.session() as s:
        await s.execute(update(User).where(User.id == owner.id).values(created_at=datetime(2026, 12, 31, 12, tzinfo=UTC)))
    assert await app.services.promo.invite(app.env.bot) == 1, "nothing else was in the way"
