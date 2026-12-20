import time

from aiogram.methods import SendMessage

from tests.conftest import OWNER_ID, App
from tests.test_business import connect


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


async def test_spam_over_free_limit_needs_pro(app: App) -> None:
    await connect(app)
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    await app.services.settings.set(user.id, "pro.until", 0)
    await app.owner_in_business_chat().send('.spam "x" 150')
    texts = [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID]
    assert any("Pro" in text for text in texts[-2:])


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
