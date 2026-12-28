""".twin: the AI answers the way the owner writes."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from app.integrations.ai_provider import AIResponse, AITimeout
from app.services.twin_mode import (
    FOR_OWNER,
    MIN_FOR_PORTRAIT,
    MIN_SAMPLES,
    comebacks,
    exchanges,
    facts,
    is_dig,
    like_owner,
    only_answer,
    only_pieces,
    similar,
    without_copies,
)
from tests.conftest import PARTNER_ID, App
from tests.test_ai import FakeFactory, config_overrides, fake_ai  # noqa: F401  (fixtures)
from tests.test_business import connect, dm_texts, owner_user_id
from tests.test_troll import to_partner

MINE = ["здарова", "ща буду", "ахах жиза", "го завтра", "не ну норм", "капец", "лан давай", "чё делаешь", "я в шоке)", "ок бро"]


ROWS = [(PARTNER_ID, False, True), (PARTNER_ID, True, True), (PARTNER_ID, False, False), (777, False, True)]


def says(fake: FakeFactory, text: str) -> None:
    fake.provider.answer = AIResponse(text=text, model="m", input_tokens=1, output_tokens=1)


@pytest.fixture(params=[True, False], ids=["saved", "in memory"])
async def twin(app: App, fake_ai: FakeFactory, request: pytest.FixtureRequest) -> App:  # noqa: F811
    await connect(app)
    user_id = await owner_user_id(app)
    for key in ("storage.enabled", "antidelete.enabled"):
        await app.services.settings.set(user_id, key, request.param)
    mode = app.services.twin_mode
    mode.debounce = mode.cooldown = mode.pause = 0.01
    for text in MINE:
        await app.owner_in_business_chat().send(text)
    await app.owner_in_business_chat().send(".twin")
    assert await app.services.modes.is_enabled(user_id, PARTNER_ID, "twin")
    return app


async def test_it_learns_from_the_owner_and_answers_in_several_messages(twin: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    says(fake_ai, "СМЫСЛ: хвастается котом\nРЕАКЦИЯ: удивиться\nОТВЕТ:\nЯ: ахах\nну ты даёшь")
    await twin.partner_in_business_chat().send("прикинь, я кота купил")
    await asyncio.sleep(0.3)
    assert to_partner(twin) == ["ахах", "ну ты даёшь"]
    asked = fake_ai.provider.requests[-1]
    prompt = asked.messages[0]["content"]
    assert all(text in prompt for text in MINE) and prompt.count("прикинь, я кота купил") == 1 and "→ Собеседник: прикинь" in prompt
    assert "с маленькой буквы начинает 100%" in asked.system


async def test_what_only_the_owner_can_decide_is_left_to_them(twin: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    says(fake_ai, FOR_OWNER)
    for _ in range(2):
        await twin.partner_in_business_chat().send("займи 500 <b>гривен</b>")
        await asyncio.sleep(0.2)
    assert not to_partner(twin)
    assert len([text for text in dm_texts(twin) if "промолчал" in text and "займи 500 <b>гривен</b>" in text]) == 1


async def test_it_is_honest_and_does_not_talk_over_the_owner(twin: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    await twin.partner_in_business_chat().send("это бот пишет?")
    await asyncio.sleep(0.2)
    assert "отвечает бот" in to_partner(twin)[-1] and not fake_ai.provider.requests
    twin.services.twin_mode.debounce = 0.1
    await twin.partner_in_business_chat().send("ты тут?")
    await twin.owner_in_business_chat().send("тут")
    await asyncio.sleep(0.3)
    assert len(to_partner(twin)) == 1
    await twin.owner_in_business_chat().send(".андвойник")
    await twin.partner_in_business_chat().send("ау")
    await asyncio.sleep(0.3)
    assert len(to_partner(twin)) == 1


async def test_socrates_is_silent_next_to_the_twin(twin: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    twin.services.sokrat.debounce = 0.01
    await twin.owner_in_business_chat().send(".sokrat")
    before = len(to_partner(twin))
    says(fake_ai, "ага")
    await twin.partner_in_business_chat().send("как дела")
    await asyncio.sleep(0.3)
    assert to_partner(twin)[before:] == ["ага"]


async def test_too_few_messages_of_the_owner(app: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    await connect(app)
    for text in MINE[: MIN_SAMPLES - 1]:
        await app.owner_in_business_chat().send(text)
    for text in MINE:
        await app.partner_in_business_chat().send(text)
    await app.owner_in_business_chat().send(".двойник")
    assert "твоих сообщений 9" in dm_texts(app)[-1]
    assert not await app.services.modes.is_enabled(await owner_user_id(app), PARTNER_ID, "twin")


async def test_messages_of_a_bot_and_of_other_chats_are_no_examples(app: App) -> None:
    from app.database.models import utcnow
    from app.database.repositories import MessageRepo

    await connect(app)
    user_id = await owner_user_id(app)
    async with app.services.db.session() as s:
        for number, (chat, by_bot, outgoing) in enumerate(ROWS):
            await MessageRepo(s).add(
                user_id=user_id, chat_id=chat, message_id=9000 + number, is_outgoing=outgoing, by_bot=by_bot, text=f"n{number}",
                message_type="text", timestamp=utcnow(), edit_history=[],
            )  # fmt: skip
    assert await app.services.twin_mode.samples(user_id, PARTNER_ID) == ["n0"]


def test_facts() -> None:
    text = facts(["Привет.", "ок 😀", "123", "ну..."])
    assert "начинает 67%" in text and "точку в конце ставит в 25%" in text and "смайлы есть в 25%" in text


async def test_the_style_survives_a_restart_and_is_erased_when_off(twin: App) -> None:
    user_id = await owner_user_id(twin)
    await twin.restart()
    assert set(MINE) <= set(await twin.services.twin_mode.samples(user_id, PARTNER_ID))
    await twin.owner_in_business_chat().send(".untwin")
    assert "samples" not in (await twin.services.modes.get(user_id, PARTNER_ID, "twin"))[1]
    await twin.services.modes.set(user_id, PARTNER_ID, "twin", True, {"samples": ["а", 5, None]})
    assert (await twin.services.modes.get(user_id, PARTNER_ID, "twin"))[1]["samples"] == ["а"]
    await twin.services.switch.modes_off(user_id)
    assert (await twin.services.modes.get(user_id, PARTNER_ID, "twin")) == (False, {})


@pytest.mark.parametrize(
    "text, answer",
    [
        ("СМЫСЛ: а\nРЕАКЦИЯ: б\nОТВЕТ:\nраз\nдва", "раз\nдва"),
        ("**СМЫСЛ:** а\n**РЕАКЦИЯ:** б\n**ОТВЕТ:** раз", "раз"),
        ("Смысл: а\nОтвет: раз", "раз"),
        ("просто текст", "просто текст"),
        ("СМЫСЛ: а\nРЕАКЦИЯ: б", ""),
        ("СМЫСЛ: а\nРЕАКЦИЯ: б\nраз", "раз"),
    ],
)
def test_the_notes_of_the_ai_never_reach_the_chat(text: str, answer: str) -> None:
    assert only_answer(text) == answer


@pytest.mark.parametrize("chat_id", [PARTNER_ID, None])
async def test_clearing_the_archive_erases_the_phrases_too(twin: App, chat_id: int | None) -> None:
    user_id = await owner_user_id(twin)
    await twin.services.modes.set(user_id, 777, "twin", True, {"samples": ["другой чат"]})
    await twin.services.privacy.clear_archive(user_id, chat_id)
    assert await twin.services.modes.get(user_id, PARTNER_ID, "twin") == (False, {})
    assert await twin.services.twin_mode.samples(user_id, PARTNER_ID) == []
    assert (await twin.services.modes.is_enabled(user_id, 777, "twin")) is (chat_id is not None)


@pytest.mark.parametrize(
    "samples, text, expected",
    [
        (MINE, "Ну да, капец.\nЯ в шоке, бро", "ну да капец\nя в шоке бро"),
        (MINE, "ну... 1,5 часа, ок?", "ну... 1,5 часа ок?"),
        (
            ["Привет, как ты?", "Да, конечно.", "Хорошо, договорились."],
            "Ой, здорово. Рада, что всё так.",
            "Ой, здорово. Рада, что всё так.",
        ),
        ([], "Привет, как ты.", "Привет, как ты."),
    ],
)
def test_no_commas_dots_and_capitals_when_the_owner_does_not_use_them(samples: list[str], text: str, expected: str) -> None:
    assert like_owner(text, samples) == expected


async def test_an_answer_that_is_too_correct_is_made_like_the_owners(twin: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    says(fake_ai, "ОТВЕТ:\nНу, ты даёшь, конечно.")
    await twin.partner_in_business_chat().send("прикинь")
    await asyncio.sleep(0.3)
    assert to_partner(twin) == ["ну ты даёшь конечно"]
    assert "запятые есть в 0%" in fake_ai.provider.requests[-1].system


def test_old_messages_are_not_sent_again() -> None:
    assert without_copies("Не ну норм!\nок бро\nа как зовут", [*MINE, "Ок бро"]) == "ок бро\nа как зовут", "said twice: a habit"
    assert without_copies("Феномен\nДон рас", ["Феномен", "Дон рас", "Быбил"]) == "", "said once: not a habit"


async def test_a_copy_of_an_old_message_is_asked_for_again_once(twin: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    says(fake_ai, "не ну норм")
    await twin.partner_in_business_chat().send("прикинь")
    await asyncio.sleep(0.3)
    assert len(fake_ai.provider.requests) == 2
    again = fake_ai.provider.requests[-1].messages[0]["content"].split("<chat>")[0]
    assert "обычные слова" in again and "норм" not in again, "a word said once may be a joke"
    assert to_partner(twin) == ["не ну норм"], "still a copy: better than silence"


def test_pieces_of_the_examples_are_no_answer() -> None:
    odd = ["Или Науй пылесос", "Пробка Домбаи", "ну да", "да блин"]
    assert only_pieces("Науй пылесос\nДомбаи", odd) and only_pieces("", odd)
    assert only_pieces("Быбилиин\nпробка домбай", [*odd, "Быбил"]), "changed a little"
    assert not only_pieces("да", odd) and not only_pieces("Домбаи\nсижу дома", odd)


def test_what_is_a_dig_at_the_owner() -> None:
    assert all(is_dig(text) for text in ["ты че еблан", "ну ты и клоун", "тупой что ли?", "Завали", "долбаёб", "you idiot"])
    assert not any(is_dig(text) for text in ["го в доту", "лошадь купил", "как дела", "плохо себя чувствую"])


def test_comebacks_are_paired_with_what_they_answer() -> None:
    talk = [
        (True, False, "привет"), (False, False, "ты клоун"), (False, False, "слыш"), (True, False, "от клоуна слышу"),
        (True, False, "ахах"),
        (False, False, "как дела"), (True, False, "норм"), (False, False, "ты дебил"), (True, True, "Быбил"), (False, False, "еблан"),
        (True, False, ".mute 1h"),
    ]  # fmt: skip
    assert comebacks(exchanges(talk)) == [("ты клоун / слыш", "от клоуна слышу / ахах")], "not by the bot, and not a command"


async def test_the_ai_sees_how_the_owner_snaps_back_only_when_teased(twin: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    await twin.partner_in_business_chat().send("ты клоун")
    await twin.owner_in_business_chat().send("от клоуна слышу")
    says(fake_ai, "ясно")
    await twin.partner_in_business_chat().send("чем занят")
    await asyncio.sleep(0.3)
    assert "<comebacks>" not in fake_ai.provider.requests[-1].messages[0]["content"]
    await twin.partner_in_business_chat().send("ну ты и дебил")
    await asyncio.sleep(0.3)
    shown = fake_ai.provider.requests[-1].messages[0]["content"].split("<comebacks>")[1].split("</comebacks>")[0]
    assert "Ему: ты клоун\nОн: от клоуна слышу" in shown


def test_the_most_similar_exchanges_are_chosen() -> None:
    talk: list[tuple[bool, bool, str]] = []
    for theirs, mine in [
        ("го в доту", "погнали"),
        ("как дела", "норм"),
        ("пойдёшь гулять?", "мб позже"),
        ("скинь фотку", "ща"),
        ("ты клоун", "сам"),
    ]:
        talk += [(False, False, theirs), (True, False, mine)]
    assert similar(exchanges(talk), ["го в дотку вечером"])[-1] == ("го в доту", "погнали")
    assert similar(exchanges(talk), ["гулять пойдем"])[-1] == ("пойдёшь гулять?", "мб позже")
    assert similar(exchanges(talk), ["абракадабра"]) == []


async def test_the_portrait_is_made_once_a_day_and_erased_with_the_rest(twin: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    user_id = await owner_user_id(twin)
    for number in range(MIN_FOR_PORTRAIT):
        await twin.owner_in_business_chat().send(f"ну чё там {number}")
    says(fake_ai, "Здоровается «здарова», отказывает «та забей».")
    for _ in range(2):
        await twin.partner_in_business_chat().send("прикинь")
        await asyncio.sleep(0.3)
    prompts = [request.messages[0]["content"] for request in fake_ai.provider.requests]
    assert ["<portrait>" in prompt for prompt in prompts] == [False, True, True], "one request for the portrait, then answers"
    await twin.owner_in_business_chat().send(".untwin")
    config = (await twin.services.modes.get(user_id, PARTNER_ID, "twin"))[1]
    assert not {"samples", "portrait", "portrait_day"} & set(config)


async def test_without_a_portrait_it_answers_all_the_same(twin: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    for number in range(MIN_FOR_PORTRAIT):
        await twin.owner_in_business_chat().send(f"ну чё там {number}")
    twin.services.twin_mode._new_portrait = AsyncMock(side_effect=AITimeout("slow"))  # type: ignore[method-assign]
    says(fake_ai, "сижу дома")
    await twin.partner_in_business_chat().send("прикинь")
    await asyncio.sleep(0.3)
    assert to_partner(twin) == ["сижу дома"]
