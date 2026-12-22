"""Telegram Business: connection events, dot-commands in personal chats, antidelete, echo."""

from __future__ import annotations

import asyncio

from aiogram.methods import DeleteBusinessMessages, SendDocument, SendMessage

from app.services.chat_modes import ECHO
from tests.conftest import CONNECTION_ID, OWNER_ID, PARTNER_ID, App


def dm_texts(app: App) -> list[str]:
    return [m.text or m.caption or "" for m in app.owner_dm().messages if m.from_user and m.from_user.is_bot]


async def connect(app: App) -> None:
    await app.owner.send("/start")
    await app.owner_in_business_chat().enable_business_connection()


async def owner_user_id(app: App) -> int:
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    assert user is not None
    return user.id


async def test_connection_is_announced_with_rights(app: App) -> None:
    await connect(app)
    last = dm_texts(app)[-1]
    assert "Telegram Business подключён" in last
    assert "✅" in last
    info = await app.services.business.get(CONNECTION_ID)
    assert info is not None and info.is_enabled and info.can("can_reply")


async def test_command_in_business_chat_is_deleted_and_answered_in_dm(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    delete = app.env.calls.last(DeleteBusinessMessages)
    assert delete.business_connection_id == CONNECTION_ID
    assert "Антиудаление включено" in dm_texts(app)[-1]
    # nothing was written into the conversation with Марина except the owner's own command
    replies = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    assert replies == []


async def test_antidelete_reports_deleted_and_edited_messages(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    partner = app.partner_in_business_chat()
    await partner.send("встречаемся в 19:00")
    message = partner.chat.messages[-1]
    await partner.edit(message, "встречаемся в 20:00")
    assert any("Сообщение изменено" in text and "19:00" in text and "20:00" in text for text in dm_texts(app))

    await app.owner_in_business_chat().delete_business_messages([message.message_id])
    for _ in range(50):
        if "Удалённое сообщение" in dm_texts(app)[-1]:
            break
        await asyncio.sleep(0.02)
    notice = dm_texts(app)[-1]
    assert "Удалённое сообщение" in notice
    assert "20:00" in notice
    assert "Марина" in notice


async def test_mass_deletion_sends_one_summary_with_a_file(app: App) -> None:
    from aiogram.methods import SendDocument

    # Both deletion parts must land in one window even on a slow machine (production uses 2 s).
    app.services.antidelete.bulk_window = 1.0
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    partner = app.partner_in_business_chat()
    for i in range(25):
        await partner.send(f"сообщение {i}")
    ids = [m.message_id for m in partner.chat.messages[-25:]]
    before = len(dm_texts(app))
    await app.owner_in_business_chat().delete_business_messages(ids[:12])
    await app.owner_in_business_chat().delete_business_messages(ids[12:])  # Telegram may split one deletion
    for _ in range(200):  # the file is built in the background; give a slow machine up to 10 s
        if app.env.calls.all(SendDocument):
            break
        await asyncio.sleep(0.05)
    document = app.env.calls.last(SendDocument)
    assert "Массовое удаление" in (document.caption or "") and "25" in (document.caption or "")
    assert len(dm_texts(app)) == before + 1, "only the file, no message per deleted message"


async def test_whitelist_mode_blocks_commands_until_chat_is_allowed(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    await app.services.business.set_chat_mode(user_id, "whitelist")
    await app.owner_in_business_chat().send(".echo")
    notice = app.owner_dm().messages[-1]
    assert "не разрешён" in (notice.text or "")
    assert not await app.services.modes.is_enabled(user_id, PARTNER_ID, ECHO)
    allow = notice.reply_markup.inline_keyboard[0][0]
    await app.owner.click(allow, message=notice)
    assert await app.services.business.is_chat_allowed(user_id, PARTNER_ID)
    await app.owner_in_business_chat().send(".echo")
    assert await app.services.modes.is_enabled(user_id, PARTNER_ID, ECHO)


async def test_echo_repeats_only_the_partner(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".echo")
    await app.partner_in_business_chat().send("привет!")
    echoed = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    assert [c.text for c in echoed] == ["привет!"]
    assert echoed[0].business_connection_id == CONNECTION_ID
    await app.owner_in_business_chat().send("а это пишу я")
    echoed = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    assert len(echoed) == 1, "the owner's own messages are never echoed"
    await app.owner_in_business_chat().send(".unecho")
    await app.partner_in_business_chat().send("ещё")
    assert len([c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]) == 1


async def test_disconnect_stops_tasks_and_notifies(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send('.spam "тест" 50 5')
    user_id = await owner_user_id(app)
    assert app.services.tasks.find(user_id)
    await app.owner_in_business_chat().disable_business_connection()
    assert "отключён" in dm_texts(app)[-1]
    assert not app.services.tasks.find(user_id)


async def test_antichat_builds_and_sends_html(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    for text in ("раз", "два", "три"):
        await app.partner_in_business_chat().send(text)
    await app.owner.send(".antichat")
    choice = app.owner_dm().messages[-1]
    chat_button = choice.reply_markup.inline_keyboard[0][0]
    assert "Марина" in chat_button.text
    await app.owner.click(chat_button, message=choice)
    options = app.owner_dm().require_message(choice.message_id)
    build = next(b for row in options.reply_markup.inline_keyboard for b in row if "Собрать" in b.text)
    await app.owner.click(build, message=options)
    document = app.env.calls.last(SendDocument)
    assert document.chat_id == OWNER_ID
    assert "3 сообщений" in (document.caption or "")


async def test_archive_shows_photos_inside_the_conversation(app: App) -> None:
    from sqlalchemy import select

    from app.database.models import MediaFile, StoredMessage
    from app.services.archive_service import ArchiveRequest

    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.partner_in_business_chat().send("смотри")
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    picture = app.config.media_dir / "test" / "1_cat.jpg"
    picture.parent.mkdir(parents=True, exist_ok=True)
    picture.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg")
    async with app.services.archive.db.session() as s:
        row = (await s.execute(select(StoredMessage).where(StoredMessage.text == "смотри"))).scalar_one()
        s.add(
            MediaFile(
                message_id=row.id,
                media_type="photo",
                file_id="x",
                file_path=picture.relative_to(app.config.storage_dir).as_posix(),
                status="saved",
            )
        )
        await s.commit()
    result = await app.services.archive.build(ArchiveRequest(owner.id, OWNER_ID, PARTNER_ID, None, None, True, "ru", "Europe/Kyiv"))
    try:
        html = result.path.read_text(encoding="utf-8")
        assert '<img src="data:image/jpeg;base64,' in html, "the photo is inside the page"
        assert "смотри" in html and result.media == 1
        assert "<script" not in html and "metadata.json" not in html
    finally:
        await app.services.archive.cleanup(result)


async def test_mute_in_business_chat_deletes_partner_messages(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".mute 1h")
    assert any("заглушён" in (c.text or "") for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID)
    before = app.env.calls.count(DeleteBusinessMessages)
    await app.partner_in_business_chat().send("ты тут?")
    assert app.env.calls.count(DeleteBusinessMessages) == before + 1
    await app.owner_in_business_chat().send(".unmute")
    count = app.env.calls.count(DeleteBusinessMessages)
    await app.partner_in_business_chat().send("ау")
    assert app.env.calls.count(DeleteBusinessMessages) == count
    assert count > before


async def test_bull_in_business_chat_auto_replies_one_to_three(app: App, monkeypatch) -> None:
    import asyncio

    import app.handlers.business as business

    monkeypatch.setattr(business.random, "uniform", lambda a, b: 0)
    await connect(app)
    await app.owner_in_business_chat().send(".bull")
    assert not [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID], "nothing is sent until the partner writes"
    await app.partner_in_business_chat().send("привет")
    await asyncio.gather(*business._bull_tasks)
    sent = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    assert 1 <= len(sent) <= 3
    await app.owner_in_business_chat().send(".unbull")
    business._bull_last.clear()
    await app.partner_in_business_chat().send("ещё")
    await asyncio.gather(*business._bull_tasks)
    assert len([c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]) == len(sent)


async def _wait_sent(app: App, chat_id: int, expected: int, limit: float = 5.0) -> int:
    import asyncio

    loop = asyncio.get_running_loop()
    deadline = loop.time() + limit
    while True:
        sent = len([c for c in app.env.calls.all(SendMessage) if c.chat_id == chat_id and c.text == "x"])
        if sent >= expected or loop.time() > deadline:
            return sent
        await asyncio.sleep(0.05)


async def test_spam_sends_quietly_one_by_one(app: App, monkeypatch) -> None:
    import asyncio

    from app.integrations.telegram import ChatSender

    times: list[float] = []
    original = ChatSender.send_text

    async def timed(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        times.append(asyncio.get_running_loop().time())
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(ChatSender, "send_text", timed)
    await connect(app)
    dm_before = len([c for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID])
    await app.owner_in_business_chat().send('.spam "x" 10 0.1')
    assert await _wait_sent(app, PARTNER_ID, 10) == 10
    dm_after = len([c for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID])
    assert dm_after == dm_before, "no 'started' / 'finished' status messages"
    gaps = [b - a for a, b in zip(times[-10:], times[-9:], strict=False)]
    assert len(gaps) == 9 and min(gaps) > 0.05, "an even pace, no bursts"
    assert sum(gaps) < 2, "still fast"


async def test_spam_is_capped_at_100(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send('.spam "x" 101 0.1')
    assert await _wait_sent(app, PARTNER_ID, 1, limit=0.3) == 0, "over 100 is never sent"
    assert not [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID and c.reply_markup is not None]


async def test_partner_stop_word_stops_spam(app: App) -> None:
    import asyncio

    await connect(app)
    await app.owner_in_business_chat().send('.spam "x" 100 0.1')
    assert await _wait_sent(app, PARTNER_ID, 5, limit=2) >= 5
    await app.partner_in_business_chat().send("стоп")
    await asyncio.sleep(0.3)
    stopped_at = await _wait_sent(app, PARTNER_ID, 10_000, limit=0.1)
    assert stopped_at < 100
    assert await _wait_sent(app, PARTNER_ID, 10_000, limit=1.0) == stopped_at
    dm = [c.text or "" for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID]
    assert any("стоп" in text for text in dm[-2:])
