"""The section with letters: .font, .flip, .zalgo, .morze."""

from __future__ import annotations

import unicodedata

import pytest
from aiogram.methods import SendMessage

from app.services import text_styles
from app.services.text_styles import from_morse, to_morse
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts


def bare(text: str) -> str:
    return "".join(c for c in text if not unicodedata.combining(c))


def test_flip() -> None:
    assert text_styles.flip("Привет") == "⊥ǝʚиdu"
    assert text_styles.flip("one\ntwo") == "oʍʇ\nǝuo"
    assert text_styles.flip("да 👻") == "👻 ɐɓ"


def test_zalgo_keeps_the_words_and_does_not_grow_without_end() -> None:
    cursed = text_styles.zalgo("ужас ok 5")
    assert bare(cursed) == "ужас ok 5" and cursed != "ужас ok 5"
    assert len(text_styles.zalgo("ы" * text_styles.MAX_TEXT)) <= 4096


def test_morse_there_and_back() -> None:
    assert to_morse("Привет, мир") == ".--. .-. .. .-- . - --..-- / -- .. .-."
    assert from_morse(to_morse("привет мир")) == ("привет мир", "priwet mir")
    assert from_morse("...---...") is None, "one unknown sign without spaces"
    assert from_morse("... — …") == ("смс", "sms"), "Telegram joins two dashes and three dots by itself"
    assert from_morse("ну ладно...") is None and from_morse("...") == ("с", "s")
    assert to_morse("👻") == ""


@pytest.mark.parametrize("style", [s for s in text_styles.STYLES if not s.latin_only])
def test_styles_for_any_letters(style: text_styles.Style) -> None:
    assert style.write("Привет") != "Привет" and len(style.write("я" * text_styles.MAX_TEXT)) <= 4096


@pytest.mark.parametrize("style", [s for s in text_styles.STYLES if s.latin_only])
def test_latin_styles(style: text_styles.Style) -> None:
    written = style.write("Hello z")
    assert unicodedata.normalize("NFKC", written) == "Hello z" and written != "Hello z"


@pytest.mark.parametrize(
    ("command", "result"),
    [(".flip кот", "⊥оʞ"), (".morze кот", "-.- --- -"), (".font мини кот", "ᴋоᴛ"), (".font wide кот", "к о т"), ('.flip "да', "ɐɓ„")],
)
async def test_the_partner_gets_the_result(app: App, command: str, result: str) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(command)
    sent = app.env.calls.last(SendMessage)
    assert (sent.chat_id, sent.business_connection_id, sent.text) == (PARTNER_ID, CONNECTION_ID, result)


async def test_a_reply_takes_the_text_of_the_message(app: App) -> None:
    await connect(app)
    partner, owner = app.partner_in_business_chat(), app.owner_in_business_chat()
    await partner.send("кот")
    await owner.reply(partner.chat.messages[-1], ".flip")
    assert app.env.calls.last(SendMessage).text == "⊥оʞ"


async def test_morse_of_the_partner_is_read_only_to_the_owner(app: App) -> None:
    await connect(app)
    partner, owner = app.partner_in_business_chat(), app.owner_in_business_chat()
    await partner.send(".--. .-. .. .-- . -")
    in_chat = len(partner.chat.messages)
    await owner.reply(partner.chat.messages[-1], ".morze")
    assert "привет" in dm_texts(app)[-1] and "priwet" in dm_texts(app)[-1]
    assert len(partner.chat.messages) == in_chat


async def test_a_latin_font_tells_that_it_has_no_russian_letters(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".font готика привет")
    assert "английск" in dm_texts(app)[-1]


async def test_the_list_of_fonts(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".font")
    assert all(style.ru in dm_texts(app)[-1] for style in text_styles.STYLES)
