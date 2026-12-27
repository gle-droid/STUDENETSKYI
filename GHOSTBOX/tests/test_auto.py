""".auto: the owner's own answers to words, in every private chat of the bot."""

from __future__ import annotations

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import SendMessage

from app.commands.errors import UsageError
from app.commands.implementations.auto import parse_auto
from app.commands.parser import parse_command
from app.services.keyword_service import MAX_RULES, Rule
from tests.conftest import MEMBER_ID, App
from tests.test_afk import answers, other
from tests.test_business import connect, dm_texts, owner_user_id


@pytest.fixture
async def shop(app: App) -> App:
    await connect(app)
    await app.owner_in_business_chat().send(".auto цен*, сколько стоит = 1500 грн")
    await app.owner.send(".auto доставка = Новой почтой, 1–2 дня")
    return app


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (".auto", None),
        (".auto цена = 1500 грн", Rule(("цена",), "1500 грн")),
        (".auto Цена,  ПРАЙС = 1500", Rule(("цена", "прайс"), "1500")),
        (".auto цена=2+2=4", Rule(("цена",), "2+2=4")),
        ('.auto "карта" = номер\nвторая строка', Rule(("карта",), "номер\nвторая строка")),
        (".auto где ты? = дома", Rule(("где ты",), "дома")),
        ('.auto цена = он сказал "да" и \'нет', Rule(("цена",), 'он сказал "да" и \'нет')),
    ],
)
def test_words_and_answer(command: str, expected: Rule | None) -> None:
    parsed = parse_command(command)
    assert parsed is not None and parse_auto(parsed) == expected


@pytest.mark.parametrize(
    "command", [".auto цена", ".auto = 5", ".auto цена =", ".auto * = эй", ".auto а = эй", f".auto цена = {'я' * 1001}", ".auto , = эй"]
)
def test_wrong_rule(command: str) -> None:
    parsed = parse_command(command)
    assert parsed is not None
    with pytest.raises(UsageError):
        parse_auto(parsed)


async def test_a_word_gets_its_answer_in_every_chat(shop: App) -> None:
    await shop.partner_in_business_chat().send("Привет! Какая ЦЕНА?")
    await other(shop).send("а доставка есть?")
    await other(shop).send("оценка пять")
    assert answers(shop) == ["1500 грн"]
    assert answers(shop, MEMBER_ID) == ["Новой почтой, 1–2 дня"], "«оценка» is another word"


async def test_two_questions_in_one_message(shop: App) -> None:
    await shop.partner_in_business_chat().send("сколько стоит и какая доставка")
    assert answers(shop) == ["1500 грн\n\nНовой почтой, 1–2 дня"]


async def test_the_same_answer_waits_a_minute(shop: App, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr("app.services.keyword_service.now", lambda: clock[0])
    for text in ("цена", "цена?", "доставка"):
        await shop.partner_in_business_chat().send(text)
    assert answers(shop) == ["1500 грн", "Новой почтой, 1–2 дня"]
    clock[0] += 61
    await shop.partner_in_business_chat().send("так какая цена")
    assert len(answers(shop)) == 3


async def test_the_owners_own_words_get_no_answer(shop: App) -> None:
    await shop.owner_in_business_chat().send("цена 1500")
    assert answers(shop) == []


async def test_a_new_answer_replaces_the_old_one(shop: App) -> None:
    await shop.owner.send(".auto сколько стоит = 2000 грн")
    await shop.partner_in_business_chat().send("сколько стоит")
    await other(shop).send("цена")
    assert answers(shop) == ["2000 грн"] and answers(shop, MEMBER_ID) == ["1500 грн"]


async def test_list_pause_and_delete(shop: App) -> None:
    await shop.owner.send(".auto")
    assert "цен*, сколько стоит" in dm_texts(shop)[-1] and "Новой почтой" in dm_texts(shop)[-1]
    await shop.owner.send(".unauto")
    assert "на паузе" in dm_texts(shop)[-1]
    await shop.partner_in_business_chat().send("цена")
    assert answers(shop) == []
    await shop.owner.send(".auto")
    await shop.partner_in_business_chat().send("цена")
    assert answers(shop) == ["1500 грн"], "the list was not lost"
    await shop.owner.send(".unauto сколько стоит")
    await shop.owner.send(".auto")
    assert "цен*" not in dm_texts(shop)[-1] and "доставка" in dm_texts(shop)[-1]
    await shop.owner.send(".unauto все")
    await shop.owner.send(".auto")
    assert "Пока пусто" in dm_texts(shop)[-1]


async def test_who_gets_no_answer(shop: App, monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = await owner_user_id(shop)
    with monkeypatch.context() as patch:
        patch.setattr("app.services.keyword_service.CLOSED_CHATS", {MEMBER_ID})
        await other(shop).send("цена")
    await shop.services.settings.set(user_id, "commands.disabled", ["auto"])
    await other(shop).send("цена")
    await shop.services.settings.set(user_id, "commands.disabled", [])
    assert await shop.services.switch.modes_off(user_id) == 1
    await other(shop).send("цена")
    assert answers(shop, MEMBER_ID) == []


async def test_together_with_afk(shop: App) -> None:
    """A known question gets its answer, everything else «away»; both people are in the summary."""
    await shop.owner.send(".afk сплю")
    await shop.partner_in_business_chat().send("цена")
    assert answers(shop) == ["1500 грн"]
    await shop.partner_in_business_chat().send("ау")
    assert answers(shop) == ["1500 грн", "💤 Сейчас не на связи: сплю."]
    await other(shop).send("цена")
    await shop.owner.send(".unafk")
    assert "2 сообщения" in dm_texts(shop)[-1] and "Марина" in dm_texts(shop)[-1]


async def test_the_answer_that_did_not_go_is_not_waited_for(shop: App, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fails(*_: object, **__: object) -> None:
        raise TelegramNetworkError(SendMessage(chat_id=1, text="x"), "no connection")

    with monkeypatch.context() as patch:
        patch.setattr("app.services.keyword_service.ChatSender.send_text", fails)
        await shop.partner_in_business_chat().send("цена")
    await shop.partner_in_business_chat().send("цена")
    assert answers(shop) == ["1500 грн"]


async def test_after_a_restart_and_a_reset(shop: App) -> None:
    await shop.restart()
    await shop.partner_in_business_chat().send("цена")
    assert answers(shop) == ["1500 грн"]
    user_id = await owner_user_id(shop)
    await shop.services.settings.reset(user_id)
    assert len((await shop.services.settings.prefs(user_id)).get("auto")["rules"]) == 2, "the owner's own texts stay"


async def test_a_full_list_fits_in_a_message(app: App) -> None:
    await connect(app)
    rules = [[f"{n:02}{'<' * 38}", "&" * 1000] for n in range(MAX_RULES)]
    await app.services.settings.set(await owner_user_id(app), "auto", {"on": True, "rules": rules})
    await app.owner.send(".auto")
    assert f"{MAX_RULES - 1}<" in dm_texts(app)[-1] and len(dm_texts(app)[-1]) <= 4096
    await app.owner.send(".auto ещё = нет")
    assert "максимум" in dm_texts(app)[-1]
