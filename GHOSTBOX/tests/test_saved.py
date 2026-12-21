""".save / .saved / .unsave: «Избранное» by replying to a message."""

from __future__ import annotations

from aiogram.methods import SendMessage, SendPhoto
from aiogram.types import PhotoSize

from tests.conftest import OWNER_ID, App
from tests.test_business import connect, dm_texts


async def test_save_text_and_photo_then_list_search_open_delete(app: App) -> None:
    await connect(app)
    partner = app.partner_in_business_chat()
    owner = app.owner_in_business_chat()

    await partner.send("адрес: Бучa, ул. <Вокзальная> 1")
    note = partner.chat.messages[-1]
    await owner.reply(note, ".save #адрес")
    assert "Сохранено" in dm_texts(app)[-1] and "&lt;Вокзальная&gt;" in app.env.calls.last(SendMessage).text

    photo = PhotoSize(file_id="photo-1", file_unique_id="u1", width=10, height=10)
    await partner.send(None, fields={"photo": [photo], "caption": "котик"})
    picture = partner.chat.messages[-1]
    await owner.reply(picture, ".save")
    sent = [c for c in app.env.calls.all(SendPhoto) if c.photo == "photo-1"][-1]
    assert sent.chat_id == OWNER_ID and sent.photo == "photo-1" and "котик" in (sent.caption or "")

    await owner.send(".saved")
    listing = dm_texts(app)[-1]
    assert "всего 2" in listing and "котик" in listing and "#адрес" in listing

    await app.owner.send(".saved #адрес")
    found = dm_texts(app)[-1]
    assert "Вокзальная" in found and "котик" not in found

    items = await app.services.saved.search((await app.services.users.get_by_telegram_id(OWNER_ID)).id)
    first = items[-1].id
    await app.owner.send(f".saved {first}")
    assert "Вокзальная" in app.env.calls.last(SendMessage).text
    await app.owner.send(f".unsave {first}")
    assert "удалено" in dm_texts(app)[-1]
    await app.owner.send(".saved")
    assert "всего 1" in dm_texts(app)[-1]


async def test_save_needs_a_reply_and_respects_protected_content(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await app.owner.send(".save")
    assert "Ответь командой" in dm_texts(app)[-1]
    partner = app.partner_in_business_chat()
    await partner.send("секрет", fields={"has_protected_content": True})
    secret = partner.chat.messages[-1]
    await owner.reply(secret, ".save")
    assert "запрет на сохранение" in dm_texts(app)[-1]
    await app.owner.send(".saved")
    assert "пустое" in dm_texts(app)[-1]
