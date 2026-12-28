"""Pro, gifts and payments when something goes wrong half way: nobody loses paid days, and everything is explained."""

from __future__ import annotations

import asyncio
import time
from urllib.parse import unquote

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import AnswerPreCheckoutQuery, CreateInvoiceLink, SendMessage
from aiogram.types import PreCheckoutQuery, Update, User
from sqlalchemy.exc import OperationalError

from app.database.models import User as DbUser
from app.database.repositories import SettingsRepo
from app.handlers.donate import donate_screen
from app.handlers.pro import gift_screen, pro_screen
from app.i18n import t
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.crawler import press
from tests.screens import buttons_of, last_menu
from tests.test_outage import Outage, errors_logged  # noqa: F401  (fixture)

DAY = 86400


@pytest.fixture
def trial_from_start() -> bool:
    return True


async def people(app: App) -> tuple[DbUser, DbUser]:
    await app.owner.send("/start")
    await app.partner.send("/start")
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert owner is not None and partner is not None
    return owner, partner


@pytest.fixture
async def expiring(app: App) -> tuple[DbUser, DbUser]:
    """Two people whose Pro ends in an hour (neither of them is an admin)."""
    both = await people(app)
    for user in both:
        await app.services.settings.set(user.id, "pro.until", int(time.time()) + 3600)
    return both


async def test_reminders_lost_in_an_outage_come_later(app: App, expiring: tuple[DbUser, DbUser]) -> None:
    outage = Outage(app, "network", lambda method: isinstance(method, SendMessage))
    assert await app.services.pro.remind(app.env.bot) == 0
    assert len(outage.failed) == 3, "when Telegram is down the other people are not even tried"
    outage.on = False
    assert await app.services.pro.remind(app.env.bot) == 2
    assert await app.services.pro.remind(app.env.bot) == 0, "one reminder per expiry"


async def test_someone_who_blocked_the_bot_does_not_stop_the_reminders(app: App, expiring: tuple[DbUser, DbUser]) -> None:
    with app.env.blocked(chat_id=OWNER_ID):
        assert await app.services.pro.remind(app.env.bot) == 1
    assert "скоро закончится" in (app.env.chat(PARTNER_ID).messages[-1].text or "")
    assert await app.services.pro.remind(app.env.bot) == 0, "and is not tried again every half an hour"


async def test_a_gift_is_not_used_up_when_the_days_cannot_be_saved(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    owner, friend = await people(app)
    growth, pro = app.services.growth, app.services.pro
    code = await growth.create_gift(owner.id, 1, 30, 99, "tx")
    before = await pro.until(friend.id)

    async def full_disk(*_: object) -> None:
        raise OperationalError("INSERT", None, Exception("database or disk is full"))

    with monkeypatch.context() as patched:
        patched.setattr(SettingsRepo, "set", full_disk)
        with pytest.raises(OperationalError):
            await growth.redeem(friend, code)
    assert await pro.until(friend.id) == before
    assert (await growth.redeem(friend, code)).status == "ok"
    assert await pro.until(friend.id) == before + 30 * DAY


def saving_days_fails(patched: pytest.MonkeyPatch, user_id: int) -> None:
    """The database breaks exactly while the Pro days of this person are being written."""
    save = SettingsRepo.set

    async def full_disk(repo: SettingsRepo, to: int, key: str, value: object) -> None:
        if (to, key) == (user_id, "pro.until"):
            raise OperationalError("INSERT", None, Exception("database or disk is full"))
        await save(repo, to, key, value)

    patched.setattr(SettingsRepo, "set", full_disk)


async def test_the_trial_is_not_used_up_when_its_days_cannot_be_saved(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    owner, _ = await people(app)
    await app.services.settings.set_many(owner.id, {"pro.trial_used": False, "pro.until": 0})  # somebody quite new
    with monkeypatch.context() as patched:
        saving_days_fails(patched, owner.id)
        with pytest.raises(OperationalError):
            await app.services.pro.start_trial(owner.id)
    assert await app.services.pro.start_trial(owner.id), "the next message starts the trial"
    assert await app.services.pro.is_pro(owner.id)


async def test_an_invitation_counts_together_with_its_days(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    owner, friend = await people(app)
    settings, growth, pro = app.services.settings, app.services.growth, app.services.pro
    await settings.set(friend.id, "ref.by", owner.id)
    with monkeypatch.context() as patched:
        saving_days_fails(patched, friend.id)
        with pytest.raises(OperationalError):
            await growth.on_trial(friend.id)
    assert not (await settings.prefs(friend.id)).get("ref.rewarded"), "no days: the bonus is still to come"

    before = await pro.until(friend.id)
    with monkeypatch.context() as patched:
        saving_days_fails(patched, owner.id)
        with pytest.raises(OperationalError):
            await growth.on_trial(friend.id)
    assert await pro.until(friend.id) == before + app.config.ref_bonus_days * DAY
    prefs = await settings.prefs(owner.id)
    assert (prefs.get("ref.count"), prefs.get("ref.days")) == (0, 0), "the screen does not promise days nobody got"


async def test_the_link_to_a_paid_gift_is_never_lost(app: App) -> None:
    """The message with it could not be sent (or was deleted): the buyer finds the gift on the screen until somebody opens it."""
    await people(app)

    async def gifts() -> list[str]:
        await app.partner.send("/menu")
        await press(app, PARTNER_ID, last_menu(app, PARTNER_ID), "n:gift")
        links = [unquote(b.url) for b in buttons_of(last_menu(app, PARTNER_ID)) if b.url]
        return [link.split("start=gift_")[1].split("&")[0] for link in links if "start=gift_" in link]

    assert await gifts() == []
    outage = Outage(app, "network", lambda method: isinstance(method, SendMessage))
    await app.partner.pay("gift_ghostbox_pro_3m", total_amount=app.config.pro_price_3m_stars)
    assert outage.failed
    outage.on = False
    (code,) = await gifts()
    await app.owner.send(f"/start gift_{code}")
    assert "Тебе подарили" in (app.owner_dm().messages[-1].text or "")
    assert await gifts() == []


async def test_a_gift_does_not_work_again_after_its_receiver_deletes_their_data(app: App) -> None:
    """The days are kept after "delete my data": with a gift that works again one payment would give Pro forever."""
    owner, friend = await people(app)
    code = await app.services.growth.create_gift(owner.id, 1, 30, 99, "tx")
    await app.partner.send(f"/start gift_{code}")
    until_ = await app.services.pro.until(friend.id)
    await app.services.privacy.wipe_user(friend.id)

    await app.partner.send(f"/start gift_{code}")
    again = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert again is not None
    assert t("ru", "gift.used") in [message.text for message in app.env.chat(PARTNER_ID).messages]
    assert await app.services.pro.until(again.id) == until_


async def test_one_gift_opened_many_times_at_once_counts_once(app: App) -> None:
    owner, friend = await people(app)
    code = await app.services.growth.create_gift(owner.id, 1, 30, 99, "tx")
    before = await app.services.pro.until(friend.id)
    results = await asyncio.gather(*(app.services.growth.redeem(friend, code) for _ in range(6)))
    assert sorted(result.status for result in results) == ["ok"] + ["used"] * 5
    assert await app.services.pro.until(friend.id) == before + 30 * DAY


@pytest.mark.parametrize("number", ["99999999999999999999999", "2147483648", "-5", "0", "abc", "", "1.5"])
async def test_a_made_up_referral_link_only_opens_the_menu(app: App, errors_logged: list[str], number: str) -> None:  # noqa: F811
    await app.partner.send(f"/start ref_{number}")
    user = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert user is not None
    assert (await app.services.settings.prefs(user.id)).get("ref.by") == 0
    assert t("ru", "menu.functions") in [b.text for b in buttons_of(last_menu(app, PARTNER_ID))], "the menu is shown"
    assert not errors_logged


@pytest.mark.parametrize("error", ["network", "flood", "refused"])
async def test_screens_say_that_payments_do_not_work_now(app: App, error: str) -> None:
    owner, _ = await people(app)
    bot = app.env.bot
    outage = Outage(app, error, lambda method: isinstance(method, CreateInvoiceLink))

    async def screens(lang: str):  # type: ignore[no-untyped-def]
        return [
            await pro_screen(app.services, bot, owner, lang),
            await gift_screen(app.services, bot, owner, lang),
            await donate_screen(bot, lang),
        ]

    for lang in ("ru", "en"):
        for screen in await screens(lang):
            assert t(lang, "pay.unavailable") in screen.text
            assert not [b for row in screen.keyboard(lang).inline_keyboard for b in row if b.url]
    outage.on = False
    for screen in await screens("ru"):
        assert t("ru", "pay.unavailable") not in screen.text
        assert len([b for row in screen.keyboard("ru").inline_keyboard for b in row if b.url]) == 4


def checkout(user_id: int, lang: str, payload: str, stars: int) -> Update:
    person = User(id=user_id, is_bot=False, first_name="x", language_code=lang)
    query = PreCheckoutQuery(id="q", from_user=person, currency="XTR", total_amount=stars, invoice_payload=payload)
    return Update(update_id=10_000_000, pre_checkout_query=query)


async def test_an_old_price_is_refused_in_the_language_of_the_buyer(app: App) -> None:
    price = app.config.pro_price_stars
    for lang, payload, stars in (("ru", "ghostbox_pro", price - 1), ("en", "ghostbox_pro", price - 1), ("ru", "made_up", 1)):
        await app.env.feed(checkout(PARTNER_ID, lang, payload, stars))
        reply = app.env.calls.last(AnswerPreCheckoutQuery)
        assert (reply.ok, reply.error_message) == (False, t(lang, "pay.outdated"))


async def test_a_lost_request_does_not_cancel_the_payment(app: App) -> None:
    app.env.on(AnswerPreCheckoutQuery).raises(TelegramNetworkError, "connection reset", times=1)
    await app.env.feed(checkout(PARTNER_ID, "ru", "ghostbox_pro", app.config.pro_price_stars))
    assert [call.ok for call in app.env.calls.all(AnswerPreCheckoutQuery)] == [True, True], "asked again after the lost request"
