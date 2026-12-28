""".info: who the owner is talking to. Only what the profile shows to everybody and the owner's own chat."""

from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import GetChat
from aiogram.types import Birthdate, Chat, ChatFullInfo

from tests.conftest import PARTNER_ID, App
from tests.test_business import connect, dm_texts


def profile(app: App, **fields: object) -> None:
    gifts = dict.fromkeys(("unlimited_gifts", "limited_gifts", "unique_gifts", "premium_subscription", "gifts_from_channels"), True)
    full = ChatFullInfo.model_validate(
        {"id": PARTNER_ID, "type": "private", "accent_color_id": 0, "max_reaction_count": 11, "accepted_gift_types": gifts, **fields}
    )
    app.env.on(GetChat).returns(full)


async def ask(app: App) -> str:
    await app.owner_in_business_chat().send(".info")
    return dm_texts(app)[-1]


async def test_the_card_comes_to_the_owner_and_not_to_the_chat(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.partner_in_business_chat().send("привет")
    await app.partner_in_business_chat().send("ты где")
    await app.owner_in_business_chat().send("тут")
    channel = Chat(id=-1001, type="channel", title="Мой <b>канал</b>", username="mychannel")
    profile(
        app, first_name="Аня", last_name="<i>К</i>", username="anya", active_usernames=["anya", "anya2"],
        bio="люблю <b>кофе</b> & сон", birthdate=Birthdate(day=5, month=3, year=2001), personal_chat=channel,
    )  # fmt: skip
    text = await ask(app)
    # The tags of the person are shown as they are, they change nothing in the card.
    parts = ("Аня <i>К</i>", "@anya, @anya2", str(PARTNER_ID), "люблю <b>кофе</b> & сон", "05.03.2001", "Мой <b>канал</b> @mychannel")
    for part in parts:
        assert part in text, (part, text)
    assert "Сообщений: 3. Ты: 1, собеседник: 2" in text
    assert not [m for m in app.partner_in_business_chat().chat.messages if m.sender_business_bot is not None]


async def test_an_empty_profile_and_no_saved_messages(app: App) -> None:
    await connect(app)
    profile(app, first_name="Аня")
    text = await ask(app)
    assert "Аня" in text and str(PARTNER_ID) in text and "None" not in text
    assert "Сообщений" not in text, "nothing is saved, so nothing is made up"


async def test_a_profile_telegram_does_not_show(app: App) -> None:
    await connect(app)
    app.env.on(GetChat).raises(TelegramBadRequest, "Bad Request: chat not found")
    text = await ask(app)
    assert str(PARTNER_ID) in text and "не показал" in text


async def test_a_birthday_without_a_year(app: App) -> None:
    await connect(app)
    profile(app, first_name="Аня", birthdate=Birthdate(day=5, month=3))
    text = await ask(app)
    assert "05.03" in text and "05.03." not in text
