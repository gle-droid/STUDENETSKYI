""".ghost: copies to the DM, replies back into the chat, «Read» button, vanishing own messages."""

from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest, TelegramServerError
from aiogram.methods import AnswerCallbackQuery, DeleteBusinessMessages, ReadBusinessMessage, SendMessage
from aiogram.types import Sticker

from app.services.chat_modes import VANISH
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts, owner_user_id


async def test_ghost_copies_messages_and_replies_from_the_dm(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".ghost")
    assert "Ghost Mode" in dm_texts(app)[-1]

    await app.partner_in_business_chat().send("ты где <пропал>?")
    copy = app.owner_dm().messages[-1]
    assert "ты где <пропал>?" in (copy.text or "")
    assert copy.reply_markup is not None

    await app.owner.reply(copy, "тут я")
    sent = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID and c.text == "тут я"]
    assert sent and sent[-1].business_connection_id == CONNECTION_ID
    assert "Отправлено" in dm_texts(app)[-1]

    button = copy.reply_markup.inline_keyboard[0][1]
    await app.owner.click(button, message=copy)
    read = app.env.calls.last(ReadBusinessMessage)
    assert read.chat_id == PARTNER_ID and read.business_connection_id == CONNECTION_ID

    await app.owner_in_business_chat().send(".unghost")
    before = len(app.owner_dm().messages)
    await app.partner_in_business_chat().send("алло")
    assert len(app.owner_dm().messages) == before


def sent_to_partner(app: App) -> list[str]:
    return [c.text for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]


async def test_reply_button_sends_exactly_one_message(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".ghost")
    await app.partner_in_business_chat().send("ты где?")
    copy = app.owner_dm().messages[-1]
    button = copy.reply_markup.inline_keyboard[0][0]

    await app.owner.click(button, message=copy)
    assert "Пиши ответ" in dm_texts(app)[-1]
    assert app.env.calls.count(ReadBusinessMessage) == 0
    await app.owner.send("скоро буду")
    await app.owner.send("это уже боту")
    assert sent_to_partner(app) == ["скоро буду"]
    assert app.env.calls.count(ReadBusinessMessage) == 0, "answering does not mark the chat as read"

    await app.owner.click(button, message=copy)
    prompt = app.owner_dm().messages[-1]
    await app.owner.click(prompt.reply_markup.inline_keyboard[0][0], message=prompt)
    await app.owner.send("передумал")
    assert sent_to_partner(app) == ["скоро буду"]


async def test_old_copies_do_not_work_without_pro_or_with_the_function_off(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".ghost")
    await app.partner_in_business_chat().send("ты где?")
    copy = app.owner_dm().messages[-1]
    reply, read = copy.reply_markup.inline_keyboard[0]
    user_id = await owner_user_id(app)

    async def refused(reason: str) -> None:
        for button in (reply, read):
            app.env.calls.clear()
            await app.owner.click(button, message=copy)
            shown = app.env.calls.last(AnswerCallbackQuery)
            assert reason in shown.text and shown.show_alert
        await app.owner.reply(copy, "тут я")
        assert reason in dm_texts(app)[-1]
        await app.owner.send("а так?")
        assert sent_to_partner(app) == [] and app.env.calls.count(ReadBusinessMessage) == 0

    await app.services.switch.set(user_id, "ghost", False)
    await refused("Функции")
    await app.services.switch.set(user_id, "ghost", True)
    until = await app.services.pro.until(user_id)
    await app.services.settings.set(user_id, "pro.until", 1)
    await refused("Pro")
    await app.services.settings.set(user_id, "pro.until", until)
    await app.owner.reply(copy, "теперь тут")
    assert sent_to_partner(app) == ["теперь тут"]


async def test_an_outage_is_not_blamed_on_the_chat(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".ghost")
    await app.partner_in_business_chat().send("ты где?")
    copy = app.owner_dm().messages[-1]
    reply, read = copy.reply_markup.inline_keyboard[0]
    await app.owner.click(reply, message=copy)
    outage = app.env.on(SendMessage, chat_id=PARTNER_ID).raises(TelegramServerError, "Bad Gateway")
    with outage:
        await app.owner.send("скоро буду")
    assert "не отвечает" in dm_texts(app)[-1]
    await app.owner.send("скоро буду")
    assert "Отправлено" in dm_texts(app)[-1], "the question stays open: the text can be sent again"

    with app.env.on(ReadBusinessMessage).raises(TelegramBadRequest, "Bad Request: message not found"):
        await app.owner.click(read, message=copy)
    assert "удалено" in app.env.calls.last(AnswerCallbackQuery).text
    with app.env.on(ReadBusinessMessage).raises(TelegramServerError, "Bad Gateway"):
        await app.owner.click(read, message=copy)
    assert "не отвечает" in app.env.calls.last(AnswerCallbackQuery).text
    with app.env.on(ReadBusinessMessage).raises(TelegramServerError, "Bad Gateway", times=1):
        await app.owner.click(read, message=copy)
    assert "Отмечено" in app.env.calls.last(AnswerCallbackQuery).text, "one failure is not the end"


async def test_reply_button_expires(app: App, monkeypatch) -> None:
    monkeypatch.setattr("app.handlers.business_menu.REPLY_TTL", -1)
    await connect(app)
    await app.owner_in_business_chat().send(".ghost")
    await app.partner_in_business_chat().send("ау")
    copy = app.owner_dm().messages[-1]
    await app.owner.click(copy.reply_markup.inline_keyboard[0][0], message=copy)
    await app.owner.send("поздно")
    assert sent_to_partner(app) == []
    assert "10 минут" in dm_texts(app)[-1]


async def test_sticker_copy_can_be_answered(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".ghost")
    sticker = Sticker(file_id="st1", file_unique_id="u1", type="regular", width=1, height=1, is_animated=False, is_video=False)
    await app.partner_in_business_chat().send(None, fields={"sticker": sticker})
    copy = app.owner_dm().messages[-1]
    assert copy.sticker is not None
    await app.owner.reply(copy, "смешно")
    assert sent_to_partner(app) == ["смешно"]


async def test_ghost_time_deletes_own_messages_after_the_delay(app: App) -> None:
    await connect(app)
    owner_chat = app.owner_in_business_chat()
    await owner_chat.send(".ghost 1m")
    assert "через 1 мин" in dm_texts(app)[-1]
    await owner_chat.send("секрет")
    secret_id = owner_chat.chat.messages[-1].message_id

    user_id = await owner_user_id(app)
    _, config = await app.services.modes.get(user_id, PARTNER_ID, VANISH)
    assert [item[0] for item in config["pending"]] == [secret_id]
    assert await app.services.ghost.process_vanish() == 0, "not due yet"

    due = [[secret_id, 0, CONNECTION_ID]]
    await app.services.modes.update_config(user_id, PARTNER_ID, VANISH, pending=due)
    assert await app.services.ghost.process_vanish() == 1
    deleted = app.env.calls.last(DeleteBusinessMessages)
    assert secret_id in deleted.message_ids
    _, config = await app.services.modes.get(user_id, PARTNER_ID, VANISH)
    assert config["pending"] == []


async def test_ghost_time_is_limited_to_24_hours(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".ghost 3d")
    assert "до 24 часов" in dm_texts(app)[-1]
