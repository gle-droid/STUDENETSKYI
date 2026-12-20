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
    from aiogram.methods import EditMessageMedia, SendPhoto

    gate = app.services.channel
    gate.channel = "@ghostboxassist"
    members: set[int] = set()

    async def is_member(telegram_id: int) -> bool:
        return telegram_id in members

    gate._is_member = is_member  # type: ignore[method-assign]

    # DM: the subscribe screen instead of the menu.
    await app.owner.send("/start")
    photo = app.env.calls.last(SendPhoto)
    assert "Подпишись на канал" in (photo.caption or "")
    buttons = [b for row in photo.reply_markup.inline_keyboard for b in row]
    assert buttons[0].url == "https://t.me/ghostboxassist"
    await app.owner.click(buttons[1])  # "I subscribed" without subscribing
    assert "Подпишись на канал" in (app.env.calls.last(SendPhoto).caption or "")

    # Commands in Business chats are blocked too.
    await connect(app)
    await app.owner_in_business_chat().send(".bull")
    texts = [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID]
    assert "t.me/ghostboxassist" in texts[-1]

    members.add(OWNER_ID)
    await app.owner.click(buttons[1])
    edits = app.env.calls.all(EditMessageMedia)
    assert edits and "Подпишись" not in (edits[-1].media.caption or "")
    await app.owner_in_business_chat().send(".bull")
    texts = [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID]
    assert "t.me/ghostboxassist" not in texts[-1]
