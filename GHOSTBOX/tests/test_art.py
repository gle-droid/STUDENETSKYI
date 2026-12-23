""".art: pictures typed with letters and symbols, as plain text."""

from __future__ import annotations

from aiogram.methods import SendMessage

from app.commands.implementations.art import DRAWINGS, NAMES, PICTURES
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_business import connect


async def art(app: App, command: str) -> str:
    app.services.dispatcher._last_use.clear()
    before = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    await app.owner_in_business_chat().send(command)
    after = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
    assert len(after) == len(before) + 1, command
    call = after[-1]
    assert call.business_connection_id == CONNECTION_ID and call.parse_mode is None
    assert [(e.type, e.offset, e.length) for e in call.entities] == [("pre", 0, len(call.text))]
    return call.text


def test_every_picture_has_a_drawing_that_survives_telegram_and_fits_a_phone() -> None:
    assert DRAWINGS.keys() == PICTURES.keys() and len(set(DRAWINGS.values())) == len(PICTURES)
    for emoji, text in DRAWINGS.items():
        assert text.isascii() and text == text.strip(), "Telegram would cut the edges and shift the entity"
        assert max(map(len, text.split("\n"))) <= 28, f"a longer line wraps on a phone: {emoji}"


def test_names_do_not_repeat() -> None:
    assert len(NAMES) == sum(len(names.split()) + 1 for names in PICTURES.values())


async def test_the_same_picture_by_any_of_its_names(app: App) -> None:
    await connect(app)
    for command in (".art глаз", ".art eye", ".art 👁", ".art 👁️", ".art ГЛАЗ"):
        assert await art(app, command) == DRAWINGS["👁"]
    assert await art(app, ".art череп") == DRAWINGS["💀"]
    for command in (".art любовь", ".art 愛", ".art ❤️"):
        assert await art(app, command) == DRAWINGS["❤"]
    assert await art(app, ".art") in DRAWINGS.values()
