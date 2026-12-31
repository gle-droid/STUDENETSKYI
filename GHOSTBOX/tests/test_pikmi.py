""".pikmi: the owner's own messages turn cute right in the chat."""

from __future__ import annotations

import re
from random import Random

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteBusinessMessages, EditMessageCaption, EditMessageText, SendMessage
from aiogram.types import MessageEntity, PhotoSize

from app.integrations.telegram import ChatSender
from app.services.chat_modes import PIKMI
from app.services.pikmi_service import NOT_AGAIN, cute
from app.services.pikmi_texts import FLIRT_RU, GENERAL, SHY_START, TAILS_RU, TOPICS
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_business import connect, owner_user_id
from tests.test_nodelete import IDS, say


def edits(app: App, method: type = EditMessageText) -> list:  # type: ignore[type-arg]
    return [c for c in app.env.calls.all(method) if c.chat_id == PARTNER_ID and c.business_connection_id == CONNECTION_ID]


def part(text: str, entity: MessageEntity) -> str:
    units = text.encode("utf-16-le")
    return units[entity.offset * 2 : (entity.offset + entity.length) * 2].decode("utf-16-le")


@pytest.mark.parametrize("seed", range(40))
def test_the_text_changes_and_can_be_read(seed: int) -> None:
    source = "привет, пойдём сегодня гулять после школы"
    done = cute(source, (), Random(seed))
    assert done is not None and done[0] != source
    letters = re.sub(r"[^а-яё]", "", done[0].split("\n")[0].lower())
    assert len(letters) <= len(source) * 2, "not a mess"


@pytest.mark.parametrize("seed", range(40))
def test_what_must_stay_exact_stays(seed: int) -> None:
    source = "глянь https://t.me/durov или @durov, код 4821-55, +380501112233, a.b@mail.com завтра в 18:30"
    done = cute(source, (), Random(seed))
    assert done is not None
    for exact in ("https://t.me/durov", "@durov,", "4821-55,", "+380501112233,", "a.b@mail.com", "18:30"):
        assert exact in done[0]


@pytest.mark.parametrize("seed", range(40))
def test_bold_words_and_links_keep_their_place(seed: int) -> None:
    source = "привет 👻 смотри сюда это важно правда"
    start = len("привет 👻 ".encode("utf-16-le")) // 2
    link = MessageEntity(type="text_link", offset=start, length=len("смотри сюда"), url="https://example.com")
    done = cute(source, (link,), Random(seed))
    assert done is not None
    text, (moved,) = done
    assert part(text, moved) == "смотри сюда" and moved.url == "https://example.com"


@pytest.mark.parametrize(
    ("source", "reaction"),
    [
        ("ты серьёзно?", "наклоняет голову набок"),
        ("ты где вообще?", "ищет тебя под подушкой"),
        ("ахахах ну ты дал", "хихикает в рукавчик"),
        ("спокойной ночи", "сворачивается клубочком"),
        ("бля опять дождь", "ругается, но очень мило"),
        ("СЛЫШИШЬ МЕНЯ", "топает ножкой"),
        ("стол у окна", "поправляет бантик"),
        ("купил новый стол", "вытряхивает копилку-хрюшку"),
        ("is it true?", "tilts the head"),
    ],
)
def test_the_reaction_fits_the_message(source: str, reaction: str) -> None:
    found = [done[0] for seed in range(600) if (done := cute(source, (), Random(seed)))]
    seen = {text.split("\n")[1].strip("*") for text in found if "\n*" in text}
    mood = next(mood for mood in (*TOPICS, *GENERAL) if reaction in mood[1] + mood[2])
    fits = [m for m in (*TOPICS, *GENERAL) if m[0].search(source)]
    assert mood in fits and reaction in seen and seen <= {line for m in fits for line in (*m[1], *m[2])}


@pytest.mark.parametrize("source", ["123", "+380 50 111", "", "  "])
def test_nothing_to_make_cute(source: str) -> None:
    assert cute(source, (), Random(1)) is None


def test_a_text_that_would_not_fit_is_left_alone() -> None:
    assert cute("слово " * 680, (), Random(1), 4096) is None


async def test_on_and_off_with_one_command(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".pikmi")
    command = owner.chat.messages[-1].message_id
    (on,) = edits(app)
    assert on.message_id == command and ".pikmi" in on.text
    assert not app.env.calls.count(DeleteBusinessMessages), "the command itself turns into the answer"
    await owner.send("привет, как дела")
    message = owner.chat.messages[-1].message_id
    changed = edits(app)[-1]
    assert changed.message_id == message and changed.text != "привет, как дела"
    await owner.send(".pikmi")
    off = len(edits(app))
    assert not await app.services.modes.is_enabled(await owner_user_id(app), PARTNER_ID, PIKMI)
    await owner.send("привет снова")
    assert len(edits(app)) == off == 3
    assert not [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]


async def test_only_the_owners_messages(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".pikmi")
    before = len(edits(app))
    await app.partner_in_business_chat().send("привет, как дела")
    assert len(edits(app)) == before


async def test_a_caption(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".pikmi")
    await say(app, photo=[PhotoSize(**IDS, width=9, height=9)], caption="смотри какой закат")
    (changed,) = edits(app, EditMessageCaption)
    assert changed.caption != "смотри какой закат"


async def test_a_message_that_cannot_be_edited_stays(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".pikmi")

    async def refuse(self, message_id, text, entities=None):  # type: ignore[no-untyped-def]
        raise TelegramBadRequest(EditMessageText(text="x"), "Bad Request: message can't be edited")

    monkeypatch.setattr(ChatSender, "edit_text", refuse)
    await owner.send("привет, как дела")
    assert owner.chat.messages[-1].text == "привет, как дела"
    await owner.send(".pikmi")
    assert not await app.services.modes.is_enabled(await owner_user_id(app), PARTNER_ID, PIKMI), "it is off all the same"
    assert app.env.calls.count(DeleteBusinessMessages) == 1, "the command goes when it cannot turn into the answer"


def test_it_flirts_but_not_about_school() -> None:
    def ends(source: str) -> str:
        return "\n".join(done[0] for seed in range(900) if (done := cute(source, (), Random(seed))))

    assert "т-ты только не смотри, я краснею" in ends("стол у окна") and "*подмигивает и делает вид, что показалось*" in ends("стол у окна")
    school = ends("завтра контрольная в школе")
    assert not any(line in school for line in (*FLIRT_RU, *TAILS_RU)) and "подмигивает" not in school


def test_a_cuter_word_agrees_with_its_neighbours() -> None:
    for source in ("какое фото", "какое видео", "твоя еда"):
        for seed in range(60):
            done = cute(source, (), Random(seed))
            assert done is not None and not any(word in done[0] for word in ("фоточка", "видосик", "вкусняшки"))


@pytest.mark.parametrize(
    "source", ["да", "?", "😂😂", "...", ")))", "ыыы", "абракадабра какая-то", "смотри https://t.me/x", "zzz", "купил мотик вчера"]
)
def test_every_message_gets_an_answer(source: str) -> None:
    for seed in range(60):
        done = cute(source, (), Random(seed))
        assert done is not None and "\n" in done[0] and done[0].split("\n")[1].strip()


@pytest.mark.parametrize("source", ["у меня умер дедушка", "мама попала в аварию", "я в больнице", "соболезную"])
def test_bad_news_stays_as_it_is(source: str) -> None:
    assert cute(source, (), Random(1)) is None


@pytest.mark.parametrize("source", ["мама купила красивый телефон", "мне грустно", "я заболел", "😭"])
def test_nothing_flirty_about_the_family_or_when_it_is_bad(source: str) -> None:
    for seed in range(300):
        done = cute(source, (), Random(seed))
        assert done is not None and not any(line in done[0] for line in (*FLIRT_RU, *TAILS_RU))


async def test_remarks_do_not_repeat_in_a_row(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".pikmi")
    for number in range(NOT_AGAIN):
        await owner.send(f"стол номер {number}")
    seen = [c.text.split("\n")[1] for c in edits(app)[1:]]
    known = [line for line in (*TAILS_RU, *FLIRT_RU)]
    seen = [next((k for k in known if line.startswith(k)), line) for line in seen]
    assert len(seen) == NOT_AGAIN == len(set(seen))


def test_it_is_shy() -> None:
    texts = [done[0] for seed in range(300) if (done := cute("пойдём гулять сегодня", (), Random(seed)))]
    assert sum(re.search(r"\b(\w)-\1", text, re.IGNORECASE) is not None for text in texts) > 180, "it stutters more often than not"
    assert 30 < sum(text.startswith(SHY_START) for text in texts) < 120
