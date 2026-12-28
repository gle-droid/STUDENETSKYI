import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from aiogram.methods import SendMessage

from app.i18n import t
from tests.conftest import OWNER_ID, App
from tests.screens import buttons_of, last_menu, menu_text, text_of
from tests.test_business import connect


@pytest.fixture
def trial_from_start() -> bool:
    return True


async def test_trial_is_given_once_and_payment_extends(app: App) -> None:
    pro = app.services.pro
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    assert await pro.start_trial(user.id) in (True, False)  # /start may have granted it already
    assert await pro.start_trial(user.id) is False, "only one trial per user"
    assert await pro.is_pro(user.id)
    before = await pro.until(user.id)
    after = await pro.paid(user.id, int(time.time()) + 40 * 86400)
    assert after > before and await pro.is_pro(user.id)


async def test_bot_is_paid_after_the_trial(app: App) -> None:
    await connect(app)
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    await app.services.settings.set(user.id, "pro.trial_used", True)
    await app.services.settings.set(user.id, "pro.until", 0)
    await app.owner_in_business_chat().send(".bull")
    texts = [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID]
    assert "Пробный период закончился" in texts[-1]
    await app.services.settings.set(user.id, "pro.until", int(time.time()) + 3600)
    await app.owner_in_business_chat().send(".unbull")
    texts = [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID]
    assert "Пробный период закончился" not in texts[-1]


async def test_required_channel_gate(app: App) -> None:
    gate = app.services.channel
    gate.channel = "@ghostboxassist"
    members: set[int] = set()

    async def is_member(telegram_id: int) -> bool:
        return telegram_id in members

    gate._is_member = is_member  # type: ignore[method-assign]

    # DM: the subscribe screen instead of the menu.
    await app.owner.send("/start")
    screen = last_menu(app)
    assert "Подпишись на канал" in text_of(screen)
    channel, check = buttons_of(screen)
    assert channel.url == "https://t.me/ghostboxassist"
    await app.owner.click(check, message=screen)  # "I subscribed" without subscribing
    assert "Подпишись на канал" in menu_text(app)

    # Commands in Business chats are blocked too.
    await connect(app)
    await app.owner_in_business_chat().send(".bull")
    texts = [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID]
    assert "t.me/ghostboxassist" in texts[-1]

    members.add(OWNER_ID)
    await app.owner.click(check, message=screen)
    menu = app.owner_dm().require_message(screen.message_id)
    assert t("ru", "menu.functions") in [b.text for b in buttons_of(menu)], "the menu takes its place"
    await app.owner_in_business_chat().send(".bull")
    texts = [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID]
    assert "t.me/ghostboxassist" not in texts[-1]


async def test_plans_for_1_3_6_12_months(app: App) -> None:
    from app.services.pro_service import discount, plan_for, plans

    config = app.config
    all_plans = plans(config)
    assert [p.months for p in all_plans] == [1, 3, 6, 12]
    assert [discount(config, p) for p in all_plans] == [0, 9, 16, 24]
    assert plan_for(config, "ghostbox_pro_12m").days == 365
    assert plan_for(config, "something_else") is None

    # A longer plan bought while Pro is active adds its days to the days left.
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    before = await app.services.pro.until(user.id)
    after = await app.services.pro.paid(user.id, days=90)
    assert after - before == 90 * 86400

    # The Pro screen offers all four periods.
    from app.handlers.pro import pro_screen

    screen = await pro_screen(app.services, app.env.bot, user, "ru")
    labels = [b.text for row in screen.keyboard("ru").inline_keyboard for b in row if b.url]
    assert labels == ["1 месяц — 99 ⭐", "3 месяца — 269 ⭐ · −9%", "6 месяцев — 499 ⭐ · −16%", "12 месяцев — 899 ⭐ · −24%"]


async def test_reminds_to_renew_before_and_after_pro_ends(app: App) -> None:
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    pro = app.services.pro

    def owner_texts() -> list[str]:
        return [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID]

    await app.services.settings.set(user.id, "pro.until", int(time.time()) + 3600)
    assert await pro.remind(app.env.bot) == 1
    assert "скоро закончится" in owner_texts()[-1]
    assert await pro.remind(app.env.bot) == 0, "one reminder per expiry"

    await app.services.settings.set(user.id, "pro.until", int(time.time()) - 60)
    assert await pro.remind(app.env.bot) == 1
    assert "закончился" in owner_texts()[-1]
    last = app.env.calls.last(SendMessage)
    assert last.reply_markup.inline_keyboard[0][0].callback_data == "n:pro"
    assert await pro.remind(app.env.bot) == 0

    # Long expired: no message (e.g. right after the first deploy).
    await app.services.settings.set(user.id, "pro.until", int(time.time()) - 30 * 86400)
    assert await pro.remind(app.env.bot) == 0


async def test_referral_link_gives_both_people_pro_days(app: App) -> None:
    from tests.conftest import PARTNER_ID

    await app.owner.send("/start")
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    before = await app.services.pro.until(owner.id)
    link = app.services.growth.ref_link(owner.id)
    assert link == f"https://t.me/ghostbox_test_bot?start=ref_{owner.id}"

    await app.partner.send(f"/start ref_{owner.id}")
    friend = await app.services.users.get_by_telegram_id(PARTNER_ID)
    days = app.config.ref_bonus_days
    assert await app.services.pro.until(owner.id) - before == days * 86400
    trial_only = app.config.pro_trial_days * 86400
    assert await app.services.pro.until(friend.id) - time.time() > trial_only + (days - 1) * 86400
    texts = [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID]
    assert any("По твоей ссылке пришёл" in text for text in texts)

    # Opening the link again changes nothing.
    await app.partner.send(f"/start ref_{owner.id}")
    assert await app.services.pro.until(owner.id) - before == days * 86400


@pytest.mark.parametrize(("already", "paid"), [(4, True), (5, False)])
async def test_the_inviter_gets_days_for_the_first_five_friends(app: App, already: int, paid: bool) -> None:
    from tests.conftest import PARTNER_ID

    await app.owner.send("/start")
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    await app.services.settings.set(owner.id, "ref.count", already)
    before = await app.services.pro.until(owner.id)
    await app.partner.send(f"/start ref_{owner.id}")
    days = app.config.ref_bonus_days
    assert await app.services.pro.until(owner.id) - before == (days * 86400 if paid else 0)
    friend = await app.services.users.get_by_telegram_id(PARTNER_ID)
    own = (app.config.pro_trial_days + days - 1) * 86400
    assert await app.services.pro.until(friend.id) - time.time() > own, "the friend gets the days in any case"


async def test_gift_link_works_once_and_not_for_the_buyer(app: App) -> None:
    from tests.conftest import PARTNER_ID

    await app.owner.send("/start")
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    code = await app.services.growth.create_gift(owner.id, 3, 90, 269, "tx-gift")

    await app.owner.send(f"/start gift_{code}")
    assert "твой подарок" in (app.env.calls.last(SendMessage).text or "")

    await app.partner.send(f"/start gift_{code}")
    friend = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert await app.services.pro.until(friend.id) - time.time() > 89 * 86400
    texts = [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    assert any("подарили" in text for text in texts)

    from app.services.pro_service import plan_for

    assert plan_for(app.config, "gift_ghostbox_pro_3m").gift
    result = await app.services.growth.redeem(friend, code)
    assert result.status == "used"


async def test_the_reminder_says_what_is_lost_when_and_for_how_much(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    pro, settings = app.services.pro, app.services.settings
    shift = 3600

    async def reminder(**values: object) -> str:
        nonlocal shift
        shift += 60  # another expiry: each is told about once
        until = int(time.time()) + shift
        await settings.set_many(user.id, {"pro.until": until, **{k.replace("_", ".", 1): v for k, v in values.items()}})
        assert await pro.remind(app.env.bot) == 1
        text = app.env.calls.last(SendMessage).text
        assert datetime.fromtimestamp(until, ZoneInfo("Asia/Almaty")).strftime("%d.%m.%Y %H:%M") in text, "in the person's own time"
        return text

    await settings.set(user.id, "timezone", "Asia/Almaty")
    text = await reminder()
    assert "бот замолчит" in text and "99 ⭐" in text and "UTC" not in text
    assert "не узнаешь" not in text and "два месяца" not in text and "поймал" not in text, "nothing that is not so"
    text = await reminder(antidelete_chats=["7"], antidelete_caught=7)
    assert "удалит сообщение" in text and "не узнаешь" in text and "поймал для тебя удалённых: 7" in text
    monkeypatch.setattr(app.config, "pro_promo_until", date(2999, 1, 1))
    assert "два месяца" in await reminder() and "01.01.2999" in app.env.calls.last(SendMessage).text
    assert "два месяца" not in await reminder(promo_off=True), "no news about promotions was asked for"
    await settings.set(user.id, "pro.until", int(time.time()) - 60)
    assert await pro.remind(app.env.bot) == 1
    text = app.env.calls.last(SendMessage).text
    assert "Pro закончился, бот молчит" in text and "99 ⭐" in text and "поймал для тебя удалённых: 7" in text
