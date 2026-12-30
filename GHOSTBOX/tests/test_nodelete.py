""".nodelete: the owner's messages come back into the chat when the other person deletes them."""

from __future__ import annotations

from typing import Any

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage, SendPhoto, SendVideoNote
from aiogram.types import MessageEntity, PhotoSize, User, VideoNote

from app.services.nodelete_service import AT_ONCE, KEPT_PER_CHAT, MAX_RETURNS, PER_MINUTE
from tests.conftest import CONNECTION_ID, OWNER_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts, owner_user_id

IDS = {"file_id": "f", "file_unique_id": "u"}
MARK = "🚫 Не удалишь: "


def returned(app: App) -> list[str]:
    return [c.text for c in app.env.calls.all(SendMessage) if c.business_connection_id and c.chat_id == PARTNER_ID]


async def say(app: App, text: str = "", **fields: Any) -> int:
    owner = app.owner_in_business_chat()
    await (owner.send(fields={**fields, **({"text": text} if text else {})}) if fields else owner.send(text))
    return owner.chat.messages[-1].message_id


async def delete(app: App, *ids: int) -> None:
    await app.owner_in_business_chat().delete_business_messages(list(ids))


async def test_a_deleted_message_comes_back(app: App) -> None:
    await connect(app)
    old = await say(app, "до включения")
    await app.owner_in_business_chat().send(".nodelete")
    assert "Марина" in dm_texts(app)[-1] and ".unnodelete" in dm_texts(app)[-1]
    new = await say(app, "я тебя люблю")
    await delete(app, old)
    assert returned(app) == [], "written before the command"
    await delete(app, new)
    assert returned(app) == [MARK + "я тебя люблю"]
    call = app.env.calls.last(SendMessage)
    assert call.business_connection_id == CONNECTION_ID


async def test_the_copy_comes_back_too_but_not_for_ever(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".nodelete")
    message_id = await say(app, "ой")
    for _ in range(MAX_RETURNS + 2):
        await delete(app, message_id)
        message_id = app.owner_in_business_chat().chat.messages[-1].message_id if app.owner_in_business_chat().chat.messages else 0
    assert returned(app) == [MARK + "ой"] * MAX_RETURNS


async def test_the_newest_text_comes_back_with_its_bold_words(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".nodelete")
    bold = await say(app, text="жирно", entities=[MessageEntity(type="bold", offset=0, length=5)])
    await delete(app, bold)
    entity = app.env.calls.last(SendMessage).entities[0]
    assert (entity.type, entity.offset, entity.length) == ("bold", len(MARK.encode("utf-16-le")) // 2, 5)
    await say(app, "было")
    owner = app.owner_in_business_chat()
    message = owner.chat.messages[-1]
    await owner.edit(message, "стало")
    await delete(app, message.message_id)
    assert returned(app)[-1] == MARK + "стало"


async def test_media_come_back(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".nodelete")
    await delete(app, await say(app, photo=[PhotoSize(**IDS, width=9, height=9)], caption="море"))
    photo = app.env.calls.last(SendPhoto)
    assert (photo.photo, photo.caption, photo.business_connection_id) == ("f", MARK + "море", CONNECTION_ID)
    await delete(app, await say(app, video_note=VideoNote(**IDS, length=9, duration=1)))
    assert returned(app) == ["🚫 Не удалишь 👇"], "a round video has no caption: the mark goes before it"
    assert app.env.calls.last(SendVideoNote).video_note == "f"


async def test_long_text_fits_into_one_message(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".nodelete")
    await delete(app, await say(app, "я" * 4096))
    assert returned(app)[0].startswith(MARK + "яяя") and len(returned(app)[0]) <= 4096


async def test_what_must_not_come_back(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".nodelete")
    partner = app.partner_in_business_chat()
    await partner.send("чужое")
    await delete(app, partner.chat.messages[-1].message_id)
    await delete(app, await say(app, photo=[PhotoSize(**IDS, width=9, height=9)], has_protected_content=True))
    await delete(app, await say(app, "за меня", sender_business_bot=User(id=1, is_bot=True, first_name="GHOSTBOX")))
    by_command = await say(app, "сотри это сам")
    app.services.store.note_own_deletions(await owner_user_id(app), PARTNER_ID, [by_command])  # what `.del` does before it deletes
    await delete(app, by_command)
    await delete(app, 10**6)
    await owner.send(".ghost 5m")
    await delete(app, await say(app, "исчезну сам"))
    assert returned(app) == [] and app.env.calls.count(SendPhoto) == 0


async def test_a_cleared_chat_does_not_flood(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".nodelete")
    ids = [await say(app, str(i)) for i in range(KEPT_PER_CHAT // 4)]
    await delete(app, *ids)
    last = len(ids)
    assert returned(app) == [f"{MARK}{i}" for i in range(last - AT_ONCE, last)]
    for _ in range(PER_MINUTE):
        await delete(app, await say(app, "ещё"))
    assert len(returned(app)) == PER_MINUTE


async def test_off(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".nodelete")
    kept = await say(app, "раз")
    await owner.send(".unnodelete")
    assert "Марина" in dm_texts(app)[-1]
    await delete(app, kept, await say(app, "два"))
    await owner.send(".nodelete")
    await delete(app, kept)
    assert returned(app) == [], "what was kept is forgotten when it is switched off"


@pytest.mark.parametrize("obstacle", ["pro is over", "chat not allowed", "feature disabled", "data wiped"])
async def test_obstacles(app: App, obstacle: str) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".nodelete")
    kept = await say(app, "привет")
    user_id = await owner_user_id(app)
    if obstacle == "pro is over":
        await app.services.settings.set_many(user_id, {"pro.trial_used": True, "pro.until": 1})
    elif obstacle == "chat not allowed":
        await app.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    elif obstacle == "feature disabled":
        await app.services.settings.set(user_id, "commands.disabled", ["nodelete"])
    else:
        await app.services.privacy.wipe_user(user_id)
        assert not app.services.nodelete._kept
    await delete(app, kept)
    assert returned(app) == []


async def test_without_the_right_it_is_not_switched_on(app: App) -> None:
    await connect(app)
    info = await app.services.business.get(CONNECTION_ID)
    assert info is not None
    info.rights["can_reply"] = False
    await app.owner_in_business_chat().send(".nodelete")
    assert "Отвечать на сообщения" in dm_texts(app)[-1]
    assert not await app.services.modes.is_enabled(await owner_user_id(app), PARTNER_ID, "nodelete")


async def test_telegram_refuses(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".nodelete")
    app.env.on(SendMessage).raises(TelegramBadRequest, "Bad Request: BUSINESS_PEER_USAGE_MISSING")
    first, second = await say(app, "раз"), await say(app, "два")
    await delete(app, first, second)  # no crash: nothing to do but wait for a new message
    assert not [m for m in app.owner_in_business_chat().chat.messages if m.text and MARK in m.text]


async def test_it_works_together_with_antidelete(app: App) -> None:
    app.services.antidelete.bulk_window = 0.01
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".antidelete on")
    await owner.send(".nodelete")
    await delete(app, await say(app, "секрет"))
    await app.services.antidelete.shutdown()
    assert returned(app) == [MARK + "секрет"]
    assert MARK not in dm_texts(app)[-1]


@pytest.mark.parametrize("state", ["muted", "mute is over", "their pro is over"])
async def test_a_mute_of_the_other_person_wins(app: App, state: str) -> None:
    """They use GHOSTBOX too and have muted the owner: their bot deletes his messages, and nothing gets around it."""
    await connect(app)
    await app.owner_in_business_chat().send(".nodelete")
    await app.partner.send("/start")
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert partner is not None
    until = {"mute is over": 1}.get(state)
    await app.services.modes.set(partner.id, OWNER_ID, "mute", True, {"until": until} if until else {})
    await app.services.settings.set_many(partner.id, {"pro.trial_used": True, "pro.until": 1 if state == "their pro is over" else 2**33})
    await delete(app, await say(app, "я в муте"))
    assert returned(app) == ([] if state == "muted" else [MARK + "я в муте"])


async def test_the_owners_own_mute_goes_on(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".nodelete")
    await app.owner_in_business_chat().send(".mute")
    partner = app.partner_in_business_chat()
    await partner.send("я замучен")
    await partner.send("совсем")
    assert returned(app) == [] and not [m for m in partner.chat.messages if m.text in ("я замучен", "совсем")]
