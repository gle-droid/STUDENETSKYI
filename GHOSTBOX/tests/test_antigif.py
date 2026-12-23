""".antigif deletes stickers and GIFs and nothing else."""

from __future__ import annotations

from typing import Any

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteBusinessMessages
from aiogram.types import Animation, Document, PhotoSize, Sticker, User, Video

from tests.conftest import App
from tests.test_business import connect, dm_texts

IDS = {"file_id": "f", "file_unique_id": "u"}
STICKER = {"sticker": Sticker(**IDS, type="regular", width=9, height=9, is_animated=False, is_video=False, emoji="🔥")}
GIF_FILE = Document(**IDS, mime_type="image/gif")
# Telegram also fills `document` for a GIF
GIF = {"animation": Animation(**IDS, width=9, height=9, duration=1), "document": Document(**IDS, mime_type="video/mp4")}
UNWANTED: list[dict[str, Any]] = [STICKER, GIF, {"document": GIF_FILE}]
WANTED: list[dict[str, Any]] = [
    {"text": "🔥"},
    {"photo": [PhotoSize(**IDS, width=9, height=9)]},
    {"video": Video(**IDS, width=9, height=9, duration=1)},
    {"document": Document(**IDS, mime_type="application/pdf")},
]


def deleted(app: App) -> list[int]:
    return [i for call in app.env.calls.all(DeleteBusinessMessages) for i in call.message_ids]


@pytest.mark.parametrize("own", [False, True])
async def test_only_stickers_and_gifs_go(app: App, own: bool) -> None:
    await connect(app)
    owner, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    await owner.send(".antigif" if own else ".antigif он")
    before = len(deleted(app))
    for fields in [*UNWANTED, *WANTED]:
        await partner.send(fields=fields)
    assert len(deleted(app)) == before + len(UNWANTED)
    await owner.send(fields=STICKER)
    await owner.send(fields={**STICKER, "sender_business_bot": User(id=1, is_bot=True, first_name="GHOSTBOX")})  # sent by a bot
    assert len(deleted(app)) == before + len(UNWANTED) + own
    await owner.send(".unantigif")
    assert f"Удалено: {len(UNWANTED) + own}" in dm_texts(app)[-1]
    after = len(deleted(app))
    await partner.send(fields=STICKER)
    assert len(deleted(app)) == after


async def test_nothing_is_deleted_before_it_is_switched_on(app: App) -> None:
    await connect(app)
    await app.partner_in_business_chat().send(fields=STICKER)
    assert not deleted(app)


async def test_the_owner_learns_once_why_nothing_is_deleted(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antigif")
    app.env.on(DeleteBusinessMessages).raises(TelegramBadRequest, "Bad Request: BUSINESS_PEER_USAGE_MISSING")
    before = len(dm_texts(app))
    for _ in range(3):
        await app.partner_in_business_chat().send(fields=STICKER)
    assert len(dm_texts(app)) == before + 1 and "Проверь права бота" in dm_texts(app)[-1]
