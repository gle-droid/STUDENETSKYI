"""Pro is rebuilt from Telegram's list of Star payments after a lost database."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest
from aiogram.types import StarTransaction, StarTransactions, TransactionPartnerUser
from aiogram.types import User as TgUser
from sqlalchemy import select

from app.database.models import ActionLog
from app.services.pro_service import plans
from tests.conftest import OWNER_ID, PARTNER_ID, App

DAY = 86400


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"admin_ids": [OWNER_ID]}


def payment(tx: str, telegram_id: int, payload: str, date: datetime, refund: bool = False) -> StarTransaction:
    partner = TransactionPartnerUser(
        transaction_type="invoice_payment", user=TgUser(id=telegram_id, is_bot=False, first_name="U"), invoice_payload=payload
    )
    return StarTransaction(id=tx, amount=1, date=date, **{"receiver" if refund else "source": partner})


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

    async def transactions(self, offset: int = 0, limit: int = 100, **_) -> StarTransactions:  # type: ignore[no-untyped-def]
        return StarTransactions(transactions=rows[offset : offset + limit])

    monkeypatch.setattr(type(app.services.bot), "get_star_transactions", transactions)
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

    async def transactions(self, offset: int = 0, limit: int = 100, **_) -> StarTransactions:  # type: ignore[no-untyped-def]
        return StarTransactions(transactions=rows[offset : offset + limit])

    monkeypatch.setattr(type(app.services.bot), "get_star_transactions", transactions)
    assert (await app.services.payment_restore.run()).payments == 0

    await app.owner.send("/admin")
    panel = app.owner_dm().messages[-1]
    button = next(b for row in panel.reply_markup.inline_keyboard for b in row if b.callback_data == "n:admin_restore")
    await app.owner.click(button, message=panel)
    assert time.time() < await app.services.pro.until((await app.services.users.get_by_telegram_id(PARTNER_ID)).id)
