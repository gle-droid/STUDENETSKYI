"""Pro is rebuilt from Telegram's list of Star payments after a lost database."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from urllib.parse import unquote

import pytest
from aiogram.methods import SendMessage
from aiogram.types import StarTransaction, StarTransactions, TransactionPartnerUser
from aiogram.types import User as TgUser
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import ActionLog
from app.database.repositories import LogRepo
from app.handlers.common import plain
from app.handlers.pro import gift_screen
from app.i18n import t
from app.services.pro_service import plans
from app.services.user_service import UserService
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.crawler import press
from tests.test_outage import Outage

DAY = 86400


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"admin_ids": [OWNER_ID]}


def payment(tx: str, telegram_id: int, payload: str, date: datetime, refund: bool = False) -> StarTransaction:
    partner = TransactionPartnerUser(
        transaction_type="invoice_payment", user=TgUser(id=telegram_id, is_bot=False, first_name="U"), invoice_payload=payload
    )
    return StarTransaction(id=tx, amount=1, date=date, **{"receiver" if refund else "source": partner})


def telegram_lists(app: App, monkeypatch: pytest.MonkeyPatch, rows: list[StarTransaction]) -> None:
    async def transactions(self, offset: int = 0, limit: int = 100, **_) -> StarTransactions:  # type: ignore[no-untyped-def]
        return StarTransactions(transactions=rows[offset : offset + limit])

    monkeypatch.setattr(type(app.services.bot), "get_star_transactions", transactions)


async def gift_links(app: App, telegram_id: int) -> list[str]:
    """What the buyer sees on the gift screen: the /start payloads of the gifts nobody has opened."""
    user = await app.services.users.get_by_telegram_id(telegram_id)
    assert user is not None
    screen = await gift_screen(app.services, app.env.bot, user, "ru")
    links = [unquote(b.url) for row in screen.markup.inline_keyboard for b in row if b.url]
    return [link.split("start=")[1].split("&")[0] for link in links if "start=gift_" in link]


async def test_restores_pro_once_and_skips_refunds(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    bought = now - timedelta(days=1)
    rows = [
        payment("a", 901, "ghostbox_pro_12m", bought),
        payment("b", 901, "ghostbox_pro_12m", bought + timedelta(minutes=1)),
        payment("c", 902, "ghostbox_pro_12m", bought),
        payment("c", 902, "ghostbox_pro_12m", now, refund=True),
        payment("d", 903, "ghostbox_pro", now - timedelta(days=60)),
        payment("e", 904, "donate_1", bought),
    ]

    telegram_lists(app, monkeypatch, rows)
    result = await app.services.payment_restore.run()
    assert (result.people, result.payments) == (1, 4)
    users, pro = app.services.users, app.services.pro
    year = next(p.days for p in plans(app.config) if p.months == 12)
    buyer = await users.get_by_telegram_id(901)
    assert await pro.until(buyer.id) == int(bought.timestamp()) + 2 * year * DAY, "two purchases add up"
    assert await users.get_by_telegram_id(902) is None, "refunded"
    assert not await pro.is_pro((await users.get_by_telegram_id(903)).id), "expired long ago"

    again = await app.services.payment_restore.run()
    assert (again.people, again.payments) == (0, 0)
    stats = await app.services.admin_stats.collect()
    assert (stats.subscriptions.total, stats.donations.total, stats.paid) == (3, 1, 1)


async def test_a_payment_the_bot_already_recorded_is_not_counted_twice(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await app.partner.send("/start")
    await app.partner.pay("donate_1", total_amount=1)
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    async with app.services.db.session() as s:
        logged = await s.scalar(select(ActionLog.details).where(ActionLog.action == "donate.paid"))
    await app.services.audit.log(partner.id, "donate.paid", stars=1)  # entries of older versions have no transaction id
    rows = [payment(tx, PARTNER_ID, "donate_1", datetime.now(UTC)) for tx in (logged["tx"], "old")]

    telegram_lists(app, monkeypatch, rows)
    assert (await app.services.payment_restore.run()).payments == 0

    await app.owner.send("/admin")
    panel = app.owner_dm().messages[-1]
    button = next(b for row in panel.reply_markup.inline_keyboard for b in row if b.callback_data == "n:admin_restore")
    await app.owner.click(button, message=panel)
    assert time.time() < await app.services.pro.until((await app.services.users.get_by_telegram_id(PARTNER_ID)).id)


async def test_bought_gifts_get_new_links(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime.now(UTC)
    telegram_lists(app, monkeypatch, [payment("g", 905, "gift_ghostbox_pro_3m", now), payment("p", 906, "ghostbox_pro", now)])
    await app.owner.send("/admin")
    panel = app.owner_dm().messages[-1]
    (answer,) = await press(app, OWNER_ID, panel, "n:admin_restore")
    assert answer.text == (
        "Готово. Pro вернули людям: 1. Оплат добавлено в историю: 2.\n"
        "Среди них подарков: 1. Новые ссылки покупатели найдут в разделе «Подарить Pro»."
    )
    (gift,) = await gift_links(app, 905)
    await app.partner.send("/start")
    friend = await app.services.users.get_by_telegram_id(PARTNER_ID)
    before = await app.services.pro.until(friend.id)
    await app.partner.send(f"/start {gift}")
    assert await app.services.pro.until(friend.id) == before + 90 * DAY

    (answer,) = await press(app, OWNER_ID, panel, "n:admin_restore")
    assert "добавлено в историю: 0" in answer.text and "подарков" not in answer.text
    assert await gift_links(app, 905) == [], "one payment gives one gift"


def broken(*_: object, **__: object) -> None:
    raise OperationalError("SELECT", None, Exception("database is locked"))


@pytest.mark.parametrize("place", [(UserService, "register"), (LogRepo, "payment_known"), (AsyncSession, "flush")], ids=lambda p: p[1])
@pytest.mark.parametrize("payload", ["ghostbox_pro", "gift_ghostbox_pro"])
async def test_a_payment_the_database_did_not_take(
    app: App, monkeypatch: pytest.MonkeyPatch, place: tuple[type, str], payload: str
) -> None:
    """The person has paid. They must not hear "try again" and pay twice, and the admin learns how to add what they bought."""
    await app.partner.send("/start")
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    with monkeypatch.context() as patched:
        patched.setattr(*place, broken)
        await app.partner.pay(payload, total_amount=app.config.pro_price_stars)
    assert app.env.chat(PARTNER_ID).messages[-1].text == t("ru", "pay.not_saved", section=t("ru", "menu.pro"))
    assert t("ru", "err.generic") not in [m.text for m in app.env.chat(PARTNER_ID).messages]
    alert = app.owner_dm().messages[-1].text or ""
    assert "Оплата не записалась" in alert and t("ru", "admin.btn_restore") in alert

    telegram_lists(app, monkeypatch, [payment("x", PARTNER_ID, payload, datetime.now(UTC))])
    await app.owner.send("/admin")
    await press(app, OWNER_ID, app.owner_dm().messages[-1], "n:admin_restore")
    if payload == "ghostbox_pro":
        assert await app.services.pro.until(partner.id) > time.time() + 29 * DAY
    else:
        assert len(await gift_links(app, PARTNER_ID)) == 1


@pytest.mark.parametrize("payload", ["ghostbox_pro", "gift_ghostbox_pro"])
async def test_a_purchase_and_its_record_are_saved_together(app: App, monkeypatch: pytest.MonkeyPatch, payload: str) -> None:
    """Days without a record would be given again when Telegram repeats the payment, a gift without one by the restore."""
    await app.partner.send("/start")
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    before = await app.services.pro.until(partner.id)
    with monkeypatch.context() as patched:
        patched.setattr(LogRepo, "add", broken)
        await app.partner.pay(payload, total_amount=app.config.pro_price_stars)
    assert await app.services.pro.until(partner.id) == before
    assert await gift_links(app, PARTNER_ID) == []
    assert "не смог её записать" in (app.env.chat(PARTNER_ID).messages[-1].text or "")


async def test_a_donation_the_database_did_not_take(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await app.partner.send("/start")
    with monkeypatch.context() as patched:
        patched.setattr(LogRepo, "payment_known", broken)
        await app.partner.pay("donate_10", total_amount=10)
    assert app.env.chat(PARTNER_ID).messages[-1].text == plain(t("ru", "donate.thanks", stars=10))
    assert not [m for m in app.owner_dm().messages], "the admins are never messaged about donations"


@pytest.mark.parametrize("payload", ["ghostbox_pro", "gift_ghostbox_pro"])
async def test_a_lost_thank_you_does_not_look_like_a_lost_payment(app: App, payload: str) -> None:
    await app.partner.send("/start")
    outage = Outage(app, "network", lambda method: isinstance(method, SendMessage) and len(outage.failed) < 3)
    await app.partner.pay(payload, total_amount=app.config.pro_price_stars)
    assert len(outage.failed) == 3
    texts = [m.text for m in app.env.chat(PARTNER_ID).messages]
    assert t("ru", "err.generic") not in texts and not [text for text in texts if text and "не смог её записать" in text]
