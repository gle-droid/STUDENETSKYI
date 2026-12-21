""".stalk: a dossier from the owner's own chat, and notices when the partner returns or renames."""

from __future__ import annotations

import time

from app.services.chat_modes import STALK
from tests.conftest import App
from tests.test_business import connect, dm_texts, owner_user_id


async def test_stalk_needs_enough_messages(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.partner_in_business_chat().send("привет")
    await app.owner_in_business_chat().send(".stalk")
    assert "Мало данных" in dm_texts(app)[-1]


async def test_stalk_sends_a_detailed_dossier_and_watches(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    for i in range(12):
        await app.partner_in_business_chat().send(f"кофе сегодня? 😀 {i}")
        await app.owner_in_business_chat().send("давай")
    await app.owner_in_business_chat().send(".stalk")
    texts = "\n".join(dm_texts(app)[-4:])
    for part in ("Досье", "Кто пишет больше", "Когда пишет", "Скорость ответа", "Кто начинает", "Индекс интереса", "кофе", "Слежение"):
        assert part in texts, part

    user_id = await owner_user_id(app)
    chat_id = app.partner_in_business_chat().chat.id
    assert await app.services.modes.is_enabled(user_id, chat_id, STALK)
    # Pretend the partner went quiet two days ago under another name.
    await app.services.modes.update_config(user_id, chat_id, STALK, last=int(time.time()) - 2 * 86400, name="Старое имя")
    await app.partner_in_business_chat().send("я вернулась")
    recent = "\n".join(dm_texts(app)[-2:])
    assert "тишины" in recent and "я вернулась" in recent
    assert "Старое имя" in recent

    await app.owner_in_business_chat().send(".unstalk")
    assert not await app.services.modes.is_enabled(user_id, chat_id, STALK)
    before = len(dm_texts(app))
    await app.partner_in_business_chat().send("ещё")
    assert len(dm_texts(app)) == before
