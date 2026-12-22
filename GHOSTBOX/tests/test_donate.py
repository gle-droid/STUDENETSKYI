"""Donations: four fixed amounts in Stars, a thank-you, no Pro."""

from __future__ import annotations

from aiogram.methods import AnswerPreCheckoutQuery, CreateInvoiceLink, SendMessage

from tests.conftest import OWNER_ID, PARTNER_ID, App


async def test_donate_section_offers_four_amounts(app: App) -> None:
    await app.owner.send("/start")
    menu = app.owner_dm().messages[-1]
    button = next(b for row in menu.reply_markup.inline_keyboard for b in row if b.callback_data == "n:donate")
    await app.owner.click(button, message=menu)
    invoices = [c for c in app.env.calls.all(CreateInvoiceLink) if c.payload.startswith("donate_")]
    assert sorted(c.prices[0].amount for c in invoices) == [1, 10, 100, 1000]
    assert {c.currency for c in invoices} == {"XTR"}


async def test_checkout_accepts_only_the_exact_amount(app: App) -> None:
    async def check(payload: str, stars: int) -> bool:
        await app.owner.pre_checkout_query(payload, total_amount=stars)
        return app.env.calls.last(AnswerPreCheckoutQuery).ok

    assert await check("donate_100", 100)
    assert not await check("donate_1000", 1)
    assert not await check("donate_5", 5)
    assert await check("ghostbox_pro", app.config.pro_price_stars)


async def test_donation_thanks_the_donor_only_and_does_not_give_pro(app: App, monkeypatch) -> None:
    monkeypatch.setattr(app.services.config, "admin_ids", [PARTNER_ID])
    await app.partner.send("/start")
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    before = await app.services.pro.until(user.id)
    await app.owner.pay("donate_10", total_amount=10)
    sent = [(c.chat_id, c.text) for c in app.env.calls.all(SendMessage) if "10 ⭐" in (c.text or "")]
    assert [chat_id for chat_id, _ in sent] == [OWNER_ID], "the admin is not messaged"
    assert "Спасибо за 10 ⭐" in sent[0][1]
    assert await app.services.pro.until(user.id) == before

    await app.owner.pay("ghostbox_pro", total_amount=app.config.pro_price_stars)
    assert await app.services.pro.until(user.id) > before, "buying Pro still works"
