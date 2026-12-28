"""Anti-delete: every deleted message reaches the owner once, whatever happens with the network, a file or the bot itself."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import AnswerCallbackQuery, SendDocument, SendMessage, SendPhoto
from sqlalchemy import event, select

from app.database.models import MediaFile, StoredMessage
from app.i18n import t
from app.keyboards.callbacks import ChatCb
from app.services.archive_service import ArchiveRequest
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.crawler import callback_buttons, press
from tests.screens import button, last_menu, menu_text
from tests.test_archive import fill
from tests.test_business import connect, dm_texts, owner_user_id


async def partner_writes(app: App, *texts: str) -> list[int]:
    partner = app.partner_in_business_chat()
    for text in texts:
        await partner.send(text)
    return [m.message_id for m in partner.chat.messages[-len(texts) :]]


async def delete(app: App, ids: list[int]) -> None:
    await app.owner_in_business_chat().delete_business_messages(ids)


async def reported(app: App) -> None:
    """Wait until everything collected is sent."""
    async with asyncio.timeout(5):
        while app.services.antidelete._tasks:
            await asyncio.sleep(0.01)


@pytest.fixture
async def antidelete(app: App) -> AsyncIterator[App]:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    yield app


async def test_a_repeated_event_is_reported_once(antidelete: App) -> None:
    ids = await partner_writes(antidelete, "секрет")
    for _ in range(2):
        await delete(antidelete, ids)
        await reported(antidelete)
    assert sum("секрет" in text for text in dm_texts(antidelete)) == 1


async def test_one_lost_notice_does_not_stop_the_others(antidelete: App) -> None:
    ids = await partner_writes(antidelete, "первое", "второе", "третье")
    broken = antidelete.env.on(SendMessage).where(lambda call: "второе" in call.text).raises(TelegramNetworkError, "Bad Gateway")
    with broken:
        await delete(antidelete, ids)
        await reported(antidelete)
    texts = "\n".join(dm_texts(antidelete))
    assert "первое" in texts and "третье" in texts


async def test_short_trouble_loses_nothing(antidelete: App) -> None:
    ids = await partner_writes(antidelete, "важное")
    antidelete.env.on(SendMessage).where(lambda call: "важное" in call.text).raises(TelegramNetworkError, "Bad Gateway", times=2)
    await delete(antidelete, ids)
    await reported(antidelete)
    assert sum("важное" in text for text in dm_texts(antidelete)) == 1


async def test_media_that_cannot_be_sent_is_explained(antidelete: App) -> None:
    ids = await partner_writes(antidelete, "подпись к фото")
    await attach_photo(antidelete, ids[0], status="failed", file_path=None)
    with antidelete.env.on(SendPhoto).raises(TelegramNetworkError, "Bad Gateway"):
        await delete(antidelete, ids)
        await reported(antidelete)
    texts = dm_texts(antidelete)
    assert t("ru", "media.failed") in texts[-2] and "подпись к фото" in texts[-1]


async def attach_photo(app: App, message_id: int, **values: object) -> int:
    async with app.services.db.session() as s:
        row = await s.scalar(select(StoredMessage).where(StoredMessage.message_id == message_id, StoredMessage.chat_id == PARTNER_ID))
        assert row is not None
        media = MediaFile(message_id=row.id, media_type="photo", file_id="photo-id", **{"status": "pending", **values})
        s.add(media)
        await s.flush()
        return media.id


async def test_a_file_downloaded_a_moment_later_is_sent(antidelete: App) -> None:
    """The partner sends a photo and deletes it at once: it is still being downloaded when the deletion arrives."""
    antidelete.services.antidelete.bulk_window = 0.3
    ids = await partner_writes(antidelete, "фото")
    media_id = await attach_photo(antidelete, ids[0])
    await delete(antidelete, ids)
    path = antidelete.config.media_dir / "1" / "x.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"jpeg")
    async with antidelete.services.db.session() as s:
        media = await s.get(MediaFile, media_id)
        assert media is not None
        media.status, media.file_path = "saved", path.relative_to(antidelete.config.storage_dir).as_posix()
    await reported(antidelete)
    assert antidelete.env.calls.last(SendPhoto).photo.path == path


async def test_deleting_one_after_another_does_not_put_the_report_off(antidelete: App) -> None:
    service = antidelete.services.antidelete
    service.bulk_window, service.collect_limit = 0.3, 0.4
    ids = await partner_writes(antidelete, *(f"сообщение {number}" for number in range(8)))
    for message_id in ids:
        await delete(antidelete, [message_id])
        await asyncio.sleep(0.1)
    assert any("сообщение 0" in text for text in dm_texts(antidelete)), "the first ones do not wait for the last one"
    await reported(antidelete)
    texts = dm_texts(antidelete)
    assert [sum(f"сообщение {number}" in text for text in texts) for number in range(8)] == [1] * 8


async def test_stopping_the_bot_sends_what_is_being_collected(antidelete: App) -> None:
    antidelete.services.antidelete.bulk_window = 60
    ids = await partner_writes(antidelete, "успел удалить")
    await delete(antidelete, ids)
    started = time.monotonic()
    await antidelete.services.antidelete.shutdown()
    assert time.monotonic() - started < 3
    assert "успел удалить" in dm_texts(antidelete)[-1]


async def test_stopping_during_a_mass_deletion_names_the_place_of_the_messages(antidelete: App) -> None:
    antidelete.services.antidelete.bulk_window = 60
    ids = await partner_writes(antidelete, *(f"сообщение {number}" for number in range(25)))
    await delete(antidelete, ids)
    await antidelete.services.antidelete.shutdown()
    assert ".antichat" in dm_texts(antidelete)[-1] and "25" in dm_texts(antidelete)[-1]
    assert not antidelete.env.calls.count(SendDocument)


async def test_mass_deletion_waits_for_another_archive(antidelete: App) -> None:
    ids = await partner_writes(antidelete, *(f"сообщение {number}" for number in range(25)))
    user_id = await owner_user_id(antidelete)
    other = antidelete.services.archive.parts(ArchiveRequest(user_id, OWNER_ID, PARTNER_ID, None, None, True, "ru", "Europe/Kyiv"))
    await anext(other)
    await delete(antidelete, ids)
    await asyncio.sleep(0.2)
    assert not antidelete.env.calls.count(SendDocument)
    await other.aclose()
    await reported(antidelete)
    assert "Массовое удаление" in antidelete.env.calls.last(SendDocument).caption


async def test_file_of_a_mass_deletion_not_accepted(antidelete: App) -> None:
    ids = await partner_writes(antidelete, *(f"сообщение {number}" for number in range(25)))
    with antidelete.env.on(SendDocument).raises(TelegramNetworkError, "Request timeout error"):
        await delete(antidelete, ids)
        await reported(antidelete)
    last = dm_texts(antidelete)[-1]
    assert "Файл отправить не получилось" in last and "25" in last and "Марина" in last
    assert [p for p in antidelete.config.tmp_dir.rglob("*")] == []


async def test_a_whole_big_chat_deleted_at_once(app: App) -> None:
    """Thousands of ids in one event: a few queries, not one per message, and everything is in the file."""
    user_id = await fill(app, 1500, is_outgoing=False)
    await app.services.settings.set(user_id, "antidelete.enabled", True)
    queries: list[str] = []
    event.listen(app.services.db.engine.sync_engine, "before_cursor_execute", lambda *args: queries.append(args[2]))
    found = await app.services.store.mark_deleted(user_id, PARTNER_ID, list(range(1, 3001)))
    assert len(found) == 1500 and len(queries) < 20, queries
    assert await app.services.store.mark_deleted(user_id, PARTNER_ID, list(range(1, 3001))) == [], "already known"
    async with app.services.db.session() as s:
        assert len((await s.scalars(select(StoredMessage.id).where(StoredMessage.deleted_at.is_not(None)))).all()) == 1500


async def test_it_is_offered_right_after_the_connection_and_works_in_every_chat(app: App) -> None:
    await connect(app)
    offer = app.env.chat(OWNER_ID).messages[-1]
    assert "Антиудаление" in (offer.text or "") and "сохран" in (offer.text or ""), "it says that messages are kept"
    prefs = await app.services.settings.prefs(await owner_user_id(app))
    assert not prefs.antidelete_on, "nothing is kept until the person says so"
    await press(app, OWNER_ID, offer, "s:catch:")
    assert (await app.services.settings.prefs(await owner_user_id(app))).antidelete_on
    assert "s:catch:" not in callback_buttons(last_menu(app))
    ids = await partner_writes(app, "секрет")
    await delete(app, ids)
    await reported(app)
    assert "секрет" in dm_texts(app)[-1]


async def test_the_menu_offers_it_while_it_is_off(app: App) -> None:
    await app.owner.send("/start")
    assert "s:catch:" not in callback_buttons(last_menu(app)), "first the bot is connected"
    await connect(app)
    user_id = await owner_user_id(app)
    await app.services.switch.set(user_id, "antidelete", False)
    await app.owner.send("/menu")
    await press(app, OWNER_ID, last_menu(app), "s:catch:")
    await press(app, OWNER_ID, last_menu(app), "n:business")
    assert (await app.services.settings.prefs(user_id)).antidelete_on, "the switch of the whole function is on as well"
    await app.owner.send("/menu")
    assert "s:catch:" not in callback_buttons(last_menu(app))
    await app.services.settings.set_many(user_id, {"antidelete.enabled": False, "pro.until": 1})
    await app.owner.send("/menu")
    assert "s:catch:" not in callback_buttons(last_menu(app)), "without Pro it would not work"


async def test_the_reminder_about_pro_says_how_many_were_caught(antidelete: App) -> None:
    app = antidelete
    user_id = await owner_user_id(app)
    pro, settings = app.services.pro, app.services.settings
    await settings.set(user_id, "pro.until", int(time.time()) + 3600)
    await pro.remind(app.env.bot)
    assert "поймал" not in dm_texts(app)[-1], "nothing to boast of"
    await delete(app, await partner_writes(app, "раз", "два"))
    await app.owner_in_business_chat().send("моё")
    await delete(app, [app.owner_in_business_chat().chat.messages[-1].message_id])
    await reported(app)
    await settings.set(user_id, "pro.until", int(time.time()) + 7200)
    await pro.remind(app.env.bot)
    assert "удалённых: 2" in dm_texts(app)[-1]
    await settings.set(user_id, "pro.until", int(time.time()) - 60)
    await pro.remind(app.env.bot)
    assert "удалённых: 2" in dm_texts(app)[-1] and "Pro закончился" in dm_texts(app)[-1]


async def test_the_section_messages_switches_it_on_and_off(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)

    async def on() -> bool:
        return (await app.services.settings.prefs(user_id)).antidelete_on

    await app.owner.send("/menu")
    await press(app, OWNER_ID, last_menu(app), "n:functions")
    await press(app, OWNER_ID, last_menu(app), "c:messages")
    assert button(last_menu(app), "Антиудаление").text.endswith("❌"), "it catches nothing yet, so it is not green"
    await press(app, OWNER_ID, last_menu(app), "f:antidelete:show")
    assert "Сейчас выключено" in menu_text(app) and not await on()
    assert button(last_menu(app), "Ловить удалённые во всех чатах")
    await press(app, OWNER_ID, last_menu(app), "f:antidelete:on")
    assert await on() and "Ловит удалённые во всех чатах" in menu_text(app)
    await press(app, OWNER_ID, last_menu(app), "c:messages")
    assert button(last_menu(app), "Антиудаление").style == "success"
    await press(app, OWNER_ID, last_menu(app), "f:antidelete:show")
    await press(app, OWNER_ID, last_menu(app), "f:antidelete:off")
    assert not await on() and "Сейчас выключено" in menu_text(app)
    assert (await app.services.settings.prefs(user_id)).feature_on("antidelete"), "the command still answers"


async def test_without_pro_it_is_not_said_to_be_on(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    await app.owner.send("/menu")
    await press(app, OWNER_ID, last_menu(app), "n:functions")
    await press(app, OWNER_ID, last_menu(app), "c:messages")
    await press(app, OWNER_ID, last_menu(app), "f:antidelete:show")
    await app.services.settings.set(user_id, "pro.until", 1)
    await press(app, OWNER_ID, last_menu(app), "f:antidelete:on")
    assert not (await app.services.settings.prefs(user_id)).antidelete_on
    assert "Pro" in (app.env.calls.last(AnswerCallbackQuery).text or "")


async def stored(app: App) -> int:
    async with app.services.db.session() as s:
        return len((await s.scalars(select(StoredMessage))).all())


async def choose(app: App, action: str, chat_id: int = PARTNER_ID) -> None:
    """`.antidelete` in the chat, then a button of the question that came to the DM."""
    await app.owner_in_business_chat().send(".antidelete")
    question = app.env.chat(OWNER_ID).messages[-1]
    assert "Где ловить" in (question.text or "")
    await press(app, OWNER_ID, question, ChatCb(action=action, chat_id=chat_id).pack())


async def test_the_command_asks_where_and_catches_in_this_chat_only(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    await partner_writes(app, "до выбора")
    await choose(app, "catch_here")
    assert "в чате «" in dm_texts(app)[-1] and "сейчас их: 1" in dm_texts(app)[-1]
    prefs = await app.services.settings.prefs(user_id)
    assert not prefs.antidelete_on and prefs.antidelete_in(PARTNER_ID) and prefs.keeps_in(PARTNER_ID)
    assert not prefs.antidelete_in(555) and not prefs.keeps_in(555), "in the other chats nothing is kept"
    await delete(app, await partner_writes(app, "секрет"))
    await reported(app)
    assert "секрет" in dm_texts(app)[-1] and await stored(app) == 1


async def test_another_chat_is_neither_kept_nor_reported(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    await app.services.settings.set(user_id, "antidelete.chats", ["555"])
    await delete(app, await partner_writes(app, "секрет"))
    await reported(app)
    assert await stored(app) == 0 and not any("секрет" in text for text in dm_texts(app))
    await app.services.settings.set(user_id, "storage.enabled", True)
    await delete(app, await partner_writes(app, "архив"))
    await reported(app)
    assert await stored(app) == 1 and not any("архив" in text for text in dm_texts(app)), "kept for the archive only"


async def test_from_all_chats_to_one_and_back(antidelete: App) -> None:
    app = antidelete
    user_id = await owner_user_id(app)
    settings = app.services.settings
    await choose(app, "catch_here")
    prefs = await settings.prefs(user_id)
    assert not prefs.antidelete_on and prefs.get("antidelete.chats") == [str(PARTNER_ID)]
    await choose(app, "catch_all")
    prefs = await settings.prefs(user_id)
    assert prefs.antidelete_on and prefs.get("antidelete.chats") == [] and prefs.antidelete_in(555)
    await choose(app, "catch_off")
    assert not (await settings.prefs(user_id)).antidelete_any


async def test_words_after_the_command_and_off_in_one_chat(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    owner, settings = app.owner_in_business_chat(), app.services.settings
    await settings.set(user_id, "antidelete.chats", ["555"])
    await owner.send(".antidelete тут")
    assert (await settings.prefs(user_id)).get("antidelete.chats") == ["555", str(PARTNER_ID)]
    await owner.send(".antidelete status")
    assert "в выбранных чатах: 2" in dm_texts(app)[-1]
    await owner.send(".antidelete off")
    assert (await settings.prefs(user_id)).get("antidelete.chats") == ["555"], "the other chat goes on"
    await owner.send(".antidelete все")
    assert (await settings.prefs(user_id)).antidelete_on
    await owner.send(".antidelete off")
    assert not (await settings.prefs(user_id)).antidelete_any


async def test_the_card_tells_about_chosen_chats_and_switches_them_off(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    await app.services.settings.set(user_id, "antidelete.chats", [str(PARTNER_ID)])
    await app.owner.send("/menu")
    assert "s:catch:" not in callback_buttons(last_menu(app)), "the person has chosen already"
    await press(app, OWNER_ID, last_menu(app), "n:functions")
    await press(app, OWNER_ID, last_menu(app), "c:messages")
    assert button(last_menu(app), "Антиудаление").style == "success"
    await press(app, OWNER_ID, last_menu(app), "f:antidelete:show")
    assert "в выбранных чатах: 1" in menu_text(app) and button(last_menu(app), "Ловить удалённые во всех чатах")
    await press(app, OWNER_ID, last_menu(app), "f:antidelete:off")
    assert not (await app.services.settings.prefs(user_id)).antidelete_any


async def test_the_question_works_in_the_dm_and_refuses_a_foreign_chat_or_no_pro(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    await app.owner.send(".antidelete")
    question = app.env.chat(OWNER_ID).messages[-1]
    assert "catch_here" not in str(question.reply_markup), "there is no chat to speak of"
    await press(app, OWNER_ID, question, ChatCb(action="catch_here", chat_id=555).pack())
    assert not (await app.services.settings.prefs(user_id)).antidelete_any
    await app.services.settings.set(user_id, "pro.until", 1)
    await press(app, OWNER_ID, question, ChatCb(action="catch_all").pack())
    assert not (await app.services.settings.prefs(user_id)).antidelete_any
