""".рифма and .роль."""

from __future__ import annotations

import asyncio

import pytest
from aiogram.methods import SendMessage

from app.commands.parser import parse_command
from app.integrations.ai_provider import AIResponse
from app.services.ai_service import clean_ai_text
from app.services.bot_question import asks_if_bot
from app.services.rhyme_service import is_sad, last_word, rhymes, tease
from tests.conftest import PARTNER_ID, App
from tests.test_ai import FakeFactory, config_overrides, fake_ai  # noqa: F401  (fixtures)
from tests.test_business import connect, owner_user_id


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
    assert (parsed := parse_command(".Роль гопник")) is not None and (parsed.name, parsed.args) == ("role", ["гопник"])
    assert parse_command(".рифма") is not None and parse_command(".рифмач") is None and parse_command(".привет") is None


@pytest.mark.parametrize("swearing", [True, False])
async def test_rhyme_answers_until_switched_off(app: App, swearing: bool) -> None:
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
