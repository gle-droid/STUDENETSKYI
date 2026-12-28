""".afk: while the owner is away, everybody who writes gets one answer; later the owner sees who it was."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import SendMessage

from app.commands.errors import UsageError
from app.commands.implementations.afk import Away, parse_afk, until_time
from app.commands.parser import parse_command
from app.services.afk_service import CLOSED_CHATS, GOODBYE
from tests.conftest import CONNECTION_ID, MEMBER_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts, owner_user_id

ANSWER = "💤 Сейчас не на связи: сплю."


@pytest.fixture
async def away(app: App) -> App:
    await connect(app)
    await app.owner_in_business_chat().send(".afk сплю")
    return app


def answers(app: App, chat_id: int = PARTNER_ID) -> list[str]:
    return [call.text for call in app.env.calls.all(SendMessage) if call.chat_id == chat_id and call.business_connection_id]


def other(app: App):  # type: ignore[no-untyped-def]
    return app.env.user(MEMBER_ID).in_(MEMBER_ID, business=CONNECTION_ID)


async def is_away(app: App) -> bool:
    return bool((await app.services.settings.prefs(await owner_user_id(app))).get("afk"))


async def come_back(app: App) -> None:
    """The owner writes to somebody after the time for goodbyes."""
    await app.owner_in_business_chat().send("я тут", fields={"date": datetime.now(UTC) + timedelta(seconds=GOODBYE)})


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (".afk", Away("", None)),
        (".afk сплю", Away("сплю", None)),
        (".afk сплю до 9:00", Away("сплю", (9, 0))),
        (".afk до 21.30", Away("", (21, 30))),
        (".afk на паре, до 9", Away("на паре", (9, 0))),
        (".afk busy until 7:05", Away("busy", (7, 5))),
        (".afk еду до дома", Away("еду до дома", None)),
        ('.afk "сплю"', Away("сплю", None)),
    ],
)
def test_reason_and_time(command: str, expected: Away) -> None:
    parsed = parse_command(command)
    assert parsed is not None and parse_afk(parsed) == expected


@pytest.mark.parametrize("command", [".afk до 25:00", ".afk сплю до 9:75", f".afk {'я' * 201}"])
def test_wrong_reason_or_time(command: str) -> None:
    parsed = parse_command(command)
    assert parsed is not None
    with pytest.raises(UsageError):
        parse_afk(parsed)


def test_the_time_is_the_next_one_in_the_owners_zone() -> None:
    evening = datetime(2026, 12, 27, 21, 0, tzinfo=UTC)  # 23:00 in Kyiv
    assert until_time((9, 0), "Europe/Kyiv", evening) == datetime(2026, 12, 28, 7, 0, tzinfo=UTC).timestamp()
    assert until_time((23, 30), "Europe/Kyiv", evening) == datetime(2026, 12, 27, 21, 30, tzinfo=UTC).timestamp()
    assert until_time((23, 0), "Europe/Kyiv", evening) == datetime(2026, 12, 28, 21, 0, tzinfo=UTC).timestamp()


async def test_everybody_gets_one_answer(away: App) -> None:
    for text in ("привет", "ты где", "ау"):
        await away.partner_in_business_chat().send(text)
    await other(away).send("го в кино")
    assert answers(away) == [ANSWER] and answers(away, MEMBER_ID) == [ANSWER]
    assert await is_away(away)


async def test_the_answer_names_the_time(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".afk сплю до 9:00")
    assert "9:00" in dm_texts(app)[-1]
    await app.partner_in_business_chat().send("привет")
    assert answers(app) == ["💤 Сейчас не на связи: сплю. Отвечу после 9:00."]


async def test_without_a_reason(app: App) -> None:
    await connect(app)
    await app.owner.send(".afk")
    await app.partner_in_business_chat().send("привет")
    assert answers(app) == ["💤 Сейчас не на связи."]


async def test_the_owner_writes_and_is_back(away: App) -> None:
    await away.partner_in_business_chat().send("привет")
    await away.partner_in_business_chat().send("<b>ты где")
    await other(away).send("го в кино")
    await come_back(away)
    summary = dm_texts(away)[-1]
    assert "2 сообщения" in summary and "1 сообщение" in summary and "Марина" in summary
    assert "Ты снова пишешь" in summary, "nobody has typed .unafk: the bot says why it is off"
    assert not await is_away(away)
    await away.partner_in_business_chat().send("о")
    assert answers(away) == [ANSWER]


async def test_a_goodbye_after_the_command_does_not_switch_it_off(away: App) -> None:
    await away.owner_in_business_chat().send("всё, я спать")
    await other(away).send("не спишь?")
    assert await is_away(away) and answers(away, MEMBER_ID) == [ANSWER]
    await come_back(away)
    assert not await is_away(away)


async def test_a_command_is_not_writing_to_somebody(away: App) -> None:
    await away.owner_in_business_chat().send(".help")
    assert await is_away(away)


async def test_what_telegram_sends_by_itself_does_not_mean_the_owner_is_back(away: App) -> None:
    await away.owner_in_business_chat().send("отложенное", fields={"is_from_offline": True})
    await away.owner_in_business_chat().send("из прошлого", fields={"date": datetime.now(UTC) - timedelta(minutes=5)})
    assert await is_away(away)


async def test_an_old_message_gets_no_answer(away: App) -> None:
    await away.partner_in_business_chat().send("вчера", fields={"date": datetime.now(UTC) - timedelta(hours=1)})
    assert answers(away) == []


async def test_unafk_tells_when_nobody_wrote(away: App) -> None:
    await away.owner.send(".unafk")
    assert "Никто не писал" in dm_texts(away)[-1] and not await is_away(away)
    assert "Ты снова пишешь" not in dm_texts(away)[-1]
    await away.owner.send(".unafk")
    assert "и так выключен" in dm_texts(away)[-1]


async def test_switched_on_again_it_answers_everybody_again(away: App) -> None:
    await away.partner_in_business_chat().send("привет")
    await away.owner_in_business_chat().send(".afk в зале")
    for text in ("ау", "ты где"):
        await away.partner_in_business_chat().send(text)
    assert answers(away) == [ANSWER, "💤 Сейчас не на связи: в зале."]
    await away.owner.send(".unafk")
    assert "3 сообщения" in dm_texts(away)[-1], "what came before the second .afk is not forgotten"


async def test_it_ends_in_time_and_only_once(away: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await away.owner_in_business_chat().send(".afk сплю до 9:00")
    await away.partner_in_business_chat().send("привет")
    assert await away.services.afk.end_in_time() == 0
    later = time.time() + 2 * 86400
    monkeypatch.setattr("app.services.afk_service.now", lambda: later)
    await other(away).send("доброе утро")
    assert answers(away, MEMBER_ID) == [], "the time is over"
    assert await away.services.afk.end_in_time() == 1 and "Марина" in dm_texts(away)[-1]
    assert await away.services.afk.end_in_time() == 0


async def test_it_goes_on_after_a_restart(away: App) -> None:
    await away.partner_in_business_chat().send("привет")
    await away.restart()
    await away.partner_in_business_chat().send("ау")
    await other(away).send("привет")
    assert answers(away) == [ANSWER] and answers(away, MEMBER_ID) == [ANSWER]


async def test_who_gets_no_answer(away: App, monkeypatch: pytest.MonkeyPatch) -> None:
    assert 777000 in CLOSED_CHATS, "Telegram's login codes"
    monkeypatch.setattr("app.services.afk_service.CLOSED_CHATS", {MEMBER_ID})
    await other(away).send("код для входа 12345")
    assert answers(away, MEMBER_ID) == []
    user_id = await owner_user_id(away)
    await away.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    await away.partner_in_business_chat().send("привет")
    await away.services.business.set_chat_allowed(user_id, PARTNER_ID, True)
    await away.services.settings.set(user_id, "commands.disabled", ["afk"])
    await away.partner_in_business_chat().send("привет")
    assert answers(away) == []


async def test_only_one_of_the_automatic_answers_comes(away: App) -> None:
    await away.owner_in_business_chat().send(".echo")
    await away.partner_in_business_chat().send("привет")
    assert answers(away) == [ANSWER]
    await away.partner_in_business_chat().send("ау")
    assert answers(away) == [ANSWER, "ау"]


async def test_the_answer_that_did_not_go_is_tried_with_the_next_message(away: App, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fails(*_: object, **__: object) -> None:
        raise TelegramNetworkError(SendMessage(chat_id=1, text="x"), "no connection")

    with monkeypatch.context() as patch:
        patch.setattr("app.services.afk_service.ChatSender.send_text", fails)
        await away.partner_in_business_chat().send("привет")
    assert answers(away) == []
    await away.partner_in_business_chat().send("ау")
    assert answers(away) == [ANSWER]


async def test_an_answer_from_ghost_mode_means_the_owner_is_back(away: App, monkeypatch: pytest.MonkeyPatch) -> None:
    later = time.time() + GOODBYE
    monkeypatch.setattr("app.services.afk_service.now", lambda: later)
    await away.owner_in_business_chat().send(".ghost")
    await away.partner_in_business_chat().send("привет")
    copy = next(m for m in reversed(away.owner_dm().messages) if m.from_user.is_bot and "привет" in (m.text or ""))
    await away.owner.reply(copy, "я тут")
    assert not await is_away(away)


async def test_all_modes_off_and_no_right_to_reply(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    await app.owner.send(".afk")
    assert await app.services.switch.modes_off(user_id) == 1 and not await is_away(app)
    monkeypatch.setattr("app.services.business_service.ConnectionInfo.can", lambda self, right: right != "can_reply")
    await app.owner.send(".afk")
    assert "Отвечать на сообщения" in dm_texts(app)[-1] and not await is_away(app)


async def test_a_long_list_is_cut(away: App) -> None:
    user_id = await owner_user_id(away)
    state = dict((await away.services.settings.prefs(user_id)).get("afk"))
    state["chats"] = {str(n): [f"Имя & {n}", 1, True] for n in range(1000, 1100)}
    await away.services.settings.set(user_id, "afk", state)
    await away.owner.send(".unafk")
    assert "и ещё 70" in dm_texts(away)[-1]


async def test_the_log_tells_what_became_of_it(app: App, caplog: pytest.LogCaptureFixture) -> None:
    """«It does not work» is answered from the log. No words of anybody are in it."""
    caplog.set_level(logging.INFO, logger="ghostbox.audit")
    await connect(app)
    await app.owner.send(".afk сплю")
    await app.partner_in_business_chat().send("привет")
    await app.partner_in_business_chat().send("ау")
    await come_back(app)
    await app.owner.send(".afk")
    await app.owner.send(".unafk")
    lines = [record.getMessage() for record in caplog.records if "action=afk." in record.getMessage()]
    assert [line.split("action=")[1].split(" {")[0] for line in lines] == ["afk.answer status=ok", "afk.off status=ok", "afk.off status=ok"]
    assert "'why': 'wrote'" in lines[1] and "'people': 1" in lines[1] and "'why': 'command'" in lines[2]
    assert not any(word in line for line in lines for word in ("сплю", "привет", "Марина"))
