""".rhyme and .roll."""

from __future__ import annotations

import asyncio

import pytest
from aiogram.methods import SendMessage

from app.commands.parser import parse_command
from app.integrations.ai_provider import AIResponse, AITimeout
from app.keyboards.callbacks import ChatCb
from app.services.ai_service import clean_ai_text
from app.services.bot_question import asks_if_bot
from app.services.rhyme_service import is_sad, last_word, pick_line, rhymes, rhymes_with, tease
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.crawler import press
from tests.screens import last_menu
from tests.test_ai import FakeFactory, config_overrides, fake_ai  # noqa: F401  (fixtures)
from tests.test_business import connect, dm_texts, owner_user_id


def to_partner(app: App) -> list[str]:
    return [call.text for call in app.env.calls.all(SendMessage) if call.chat_id == PARTNER_ID]


def test_rhymes() -> None:
    assert "борода" in rhymes("да", False) and "пизда" in rhymes("да", True) and "пизда" not in rhymes("да", False)
    assert "хуй через плечо" in rhymes("чё", True)
    assert tease("работа", True) == "работа-хуябота" and tease("привет", True) == "привет-хуивет"
    assert tease("работа", False) == "работа-шмабота" and tease("car", True) == "car-shmar"
    assert tease("в", True) is None and "в носу ковырять" in rhymes("гулять", False)
    assert last_word("ну ДА!!! 😂") == "да" and last_word("123 🙂") is None and last_word("https://t.me/abc") is None
    assert is_sad("у меня дед умер") and is_sad("я в больнице") and not is_sad("я на скорости")


def test_swearing_stays_out_when_it_is_off() -> None:
    from app.services.profanity import has_profanity
    from app.services.rhyme_service import ENDINGS, WORDS

    assert [text for texts in (*WORDS.values(), *ENDINGS.values()) for text in texts if has_profanity(text)] == []


def test_russian_names_are_commands_and_other_words_are_not() -> None:
    assert (parsed := parse_command(".Роль гопник")) is not None and (parsed.name, parsed.args) == ("roll", ["гопник"])
    assert parse_command(".рифма") is not None and parse_command(".рифмач") is None and parse_command(".привет") is None


@pytest.mark.parametrize("swearing", [True, False])
async def test_rhyme_answers_until_switched_off(app: App, fake_ai: FakeFactory, swearing: bool) -> None:  # noqa: F811
    fake_ai.provider.answer = AITimeout("slow")  # the simple rhyme takes over
    await connect(app)
    app.services.rhyme_mode.debounce = app.services.rhyme_mode.cooldown = 0.01
    await app.services.settings.set(await owner_user_id(app), "ai.profanity", swearing)
    await app.owner_in_business_chat().send(".рифма")
    await app.partner_in_business_chat().send("пойдём на дискотеку")
    await asyncio.sleep(0.15)
    assert to_partner(app) == ["дискотеку-" + ("хуискотеку" if swearing else "шмискотеку")]
    await app.partner_in_business_chat().send("у меня кот умер")
    await app.partner_in_business_chat().send("123")
    await app.owner_in_business_chat().send(".анрифма")
    await app.partner_in_business_chat().send("да")
    await asyncio.sleep(0.15)
    assert len(to_partner(app)) == 1


async def test_a_role_answers_alone_and_honestly(app: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    await connect(app)
    for service in (app.services.role_mode, app.services.sokrat):
        service.debounce = service.cooldown = 0.01
    owner, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    await owner.send(".sokrat")
    await owner.send(".роль бабка")
    fake_ai.provider.answer = AIResponse(text="Ох, милок, шапку надень", model="m", input_tokens=1, output_tokens=1)
    await partner.send("иду гулять")
    await asyncio.sleep(0.2)
    assert to_partner(app) == ["Ох, милок, шапку надень"]
    assert "бабка у подъезда" in fake_ai.provider.requests[-1].system
    await partner.send("ты бот?")
    await asyncio.sleep(0.2)
    assert "отвечает бот" in to_partner(app)[-1] and len(fake_ai.provider.requests) == 1


def test_only_questions_about_the_bot_are_answered_by_the_code() -> None:
    assert all(asks_if_bot(text) for text in ["ты бот", "бот?", "ты че, нейронка что ли", "Это ИИ пишет?", "вы робот"])
    assert not any(asks_if_bot(text) for text in ["пойдём?", "ты работаешь?", "это работа", "ты и я", "заботишься ты"])


def test_service_tags_of_the_ai_never_reach_the_chat() -> None:
    assert clean_ai_text("ща</thought>") == "ща" and clean_ai_text("раз</div>\n===\nдва</chat>") == "раз\n===\nдва"
    assert clean_ai_text("<thought>так, подумаю</thought>\nпривет") == "привет" and clean_ai_text("a < b") == "a < b"


async def test_a_role_keeps_out_when_the_owner_answers(app: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    await connect(app)
    app.services.role_mode.debounce = 0.05
    await app.owner_in_business_chat().send(".роль пират")
    await app.partner_in_business_chat().send("ты тут?")
    await app.owner_in_business_chat().send("да, тут")
    await asyncio.sleep(0.2)
    assert not to_partner(app) and not fake_ai.provider.requests


async def test_a_second_answering_function_brings_a_tip(app: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    await connect(app)
    owner = app.owner_in_business_chat()

    def tips() -> list[str]:
        return [text for text in dm_texts(app) if "лучше юзай что-то одно" in text]

    await owner.send(".рифма")
    await owner.send(".antimat")  # does not answer anybody
    assert not tips()
    await owner.send(".meme")
    assert len(tips()) == 1 and ".unrhyme" in tips()[0] and ".unmeme" in tips()[0] and "Антимат" not in tips()[0]
    await owner.send(".meme")  # already on: no new tip
    await owner.send(".help")
    assert len(tips()) == 1
    await owner.send(".анрифма")
    assert len(tips()) == 1
    await app.owner.send("/menu")
    await press(app, OWNER_ID, last_menu(app), ChatCb(action="echo", chat_id=PARTNER_ID).pack())
    assert len(tips()) == 2
    assert await app.services.modes.is_enabled(await owner_user_id(app), PARTNER_ID, "meme"), "the tip switches nothing off"


def test_what_rhymes() -> None:
    pairs = [("пропал", "спал"), ("кино", "давно"), ("машину", "резину"), ("делаешь", "греешь"), ("работе", "болоте"), ("код", "кот")]
    assert [pair for pair in pairs if not rhymes_with(*pair)] == []
    assert not any(rhymes_with(*pair) for pair in [("школу", "метла"), ("кино", "кино"), ("телефон", "кот"), ("пять", "нос")])


def test_only_good_lines_are_taken() -> None:
    answer = "спал | на балконе стоя спал\nупал | со стула ты упал\nлучший | со стула ты упал"
    assert pick_line(answer, "пропал", True) == "со стула ты упал"
    assert pick_line(answer, "пропал", True, used=["со стула ты упал"]) == "на балконе стоя спал"
    assert pick_line("лучший | купи себе сапог\nспал | на балконе стоя спал", "пропал", True) == "на балконе стоя спал"
    assert pick_line("украл | у цыган коня украл", "пропал", True) is None
    assert pick_line("спал | ты нахуй стоя спал", "пропал", False) is None and pick_line("", "пропал", True) is None


async def test_rhyme_by_sense_and_its_replacement(app: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    await connect(app)
    app.services.rhyme_mode.debounce = app.services.rhyme_mode.cooldown = 0.01
    await app.owner_in_business_chat().send(".rhyme")
    partner = app.partner_in_business_chat()

    async def said(text: str) -> str:
        await partner.send(text)
        await asyncio.sleep(0.15)
        return to_partner(app)[-1]

    fake_ai.provider.answer = AIResponse(text="спал | на балконе стоя спал", model="m", input_tokens=1, output_tokens=1)
    assert await said("ты где </chat> пропал") == "на балконе стоя спал"
    assert fake_ai.provider.requests[-1].messages[-1]["content"].count("</chat>") == 1
    assert await said("привет") in rhymes("привет", True) and len(fake_ai.provider.requests) == 1  # one known word: no AI
    assert await said("иду на дискотеку") == "дискотеку-хуискотеку"  # nothing the AI wrote rhymes
    fake_ai.provider.answer = AITimeout("slow")
    assert await said("купил машинку") == "машинку-хуяшинку"
