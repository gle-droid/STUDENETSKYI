""".recap: a week of a chat in numbers, as a short film. Nothing but numbers and emoji is kept."""

from __future__ import annotations

import asyncio
import io
import subprocess
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError
from aiogram.methods import SendAnimation, SendPhoto
from PIL import Image
from sqlalchemy import select

from app.database.models import ChatDay
from app.i18n import LANGUAGES
from app.services import recap_service
from app.services.recap_service import Recap, build, emojis, empty
from app.ui import recap_film
from app.ui.recap_card import DONE, Card, draw, drawable, paint
from app.ui.recap_film import FilmError, film
from tests.conftest import CONNECTION_ID, MEMBER_ID, OWNER_ID, PARTNER_ID, App, until
from tests.crawler import callback_buttons, press
from tests.screens import last_menu
from tests.test_business import connect, dm_texts, owner_user_id

SUNDAY = datetime(2027, 1, 3, 17, 30, tzinfo=UTC)  # 19:30 in Kyiv
TODAY = SUNDAY.date()


@pytest.fixture
def trial_from_start() -> bool:
    return True


@pytest.fixture
async def chat(app: App) -> App:
    await connect(app)
    return app


@pytest.fixture(autouse=True)
def quick_film(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real one takes some seconds and has its own tests."""

    async def ready(card: Card) -> tuple[bytes, bytes]:
        return b"film", b"cover"

    monkeypatch.setattr(recap_service, "film", ready)


async def rows(app: App) -> list[ChatDay]:
    await app.services.recap.save()
    async with app.services.db.session() as s:
        return list(await s.scalars(select(ChatDay).order_by(ChatDay.user_id, ChatDay.chat_id, ChatDay.day)))


async def talk(app: App, times: int = 6) -> None:
    for n in range(times):
        await app.owner_in_business_chat().send(f"привет {n}")
        await app.partner_in_business_chat().send(f"и тебе {n}")


def cards(app: App, chat_id: int) -> list[SendAnimation]:
    return [call for call in app.env.calls.all(SendAnimation) if call.chat_id == chat_id]


def day(mine: int, theirs: int, **more: Any) -> dict[str, Any]:
    return {**empty(), "w": [mine, theirs], **more}


def week(numbers: dict[str, Any], days: int = 7) -> dict[date, dict[str, Any]]:
    return {TODAY - timedelta(days=n): numbers for n in range(days)}


async def fill(app: App, numbers: dict[str, Any], chat_id: int = PARTNER_ID, days: int = 7) -> None:
    user_id = await owner_user_id(app)
    async with app.services.db.session() as s:
        for when, row in week(numbers, days).items():
            s.add(ChatDay(user_id=user_id, chat_id=chat_id, day=when, numbers=row))


@pytest.fixture
def sunday(monkeypatch: pytest.MonkeyPatch) -> None:
    set_clock(monkeypatch, SUNDAY)


def set_clock(monkeypatch: pytest.MonkeyPatch, moment: datetime) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
            return moment.astimezone(tz)

    monkeypatch.setattr(recap_service, "datetime", Clock)


# ---------------------------------------------------------------------- counting
async def test_messages_of_both_are_counted_without_their_texts(chat: App) -> None:
    await talk(chat, 3)
    await chat.partner_in_business_chat().send("секретное слово 😂😂 ❤️")
    (row,) = await rows(chat)
    assert row.numbers["w"] == [3, 4] and row.numbers["e"] == {"😂": 2, "❤": 1}
    assert "секретное" not in str(row.numbers)


async def test_commands_and_what_the_bot_sends_are_not_counted(chat: App) -> None:
    await chat.owner_in_business_chat().send('.spam "эй" 3 0.1')
    sent = chat.owner_in_business_chat().chat.messages
    await until(lambda: [message.text for message in sent].count("эй") == 3)
    for message in [message for message in sent if message.text == "эй"]:  # Telegram tells the bot about its own messages too
        await chat.owner_in_business_chat().send("эй", fields={"sender_business_bot": message.sender_business_bot})
    await chat.partner_in_business_chat().send("хватит")
    (row,) = await rows(chat)
    assert row.numbers["w"] == [0, 1]


async def test_answers_and_beginnings(chat: App) -> None:
    start = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
    owner, partner = chat.owner_in_business_chat(), chat.partner_in_business_chat()
    for who, after in ((owner, 0), (partner, 60), (partner, 70), (owner, 270), (partner, 8 * 3600)):
        await who.send("ок", fields={"date": start + timedelta(seconds=after)})
    (row,) = await rows(chat)
    assert row.numbers["s"] == [1, 1], "the owner began, and the other one after eight hours of silence"
    assert row.numbers["a"] == [[1, 200], [1, 60]]


async def test_the_day_is_the_day_of_the_owner_and_night_is_marked(chat: App) -> None:
    await chat.services.settings.set(await owner_user_id(chat), "timezone", "Europe/Kyiv")
    await chat.partner_in_business_chat().send("не сплю", fields={"date": datetime(2026, 12, 28, 23, 30, tzinfo=UTC)})
    (row,) = await rows(chat)
    assert row.day == date(2026, 12, 29) and row.numbers["n"] == 1


async def test_counting_goes_on_after_a_restart(chat: App) -> None:
    await talk(chat, 2)
    await chat.restart()
    await talk(chat, 1)
    assert [row.numbers["w"] for row in await rows(chat)] == [[3, 3]]


async def test_nothing_is_counted_when_switched_off_forbidden_or_unpaid(chat: App) -> None:
    user_id = await owner_user_id(chat)
    await chat.services.switch.set(user_id, "recap", False)
    await talk(chat, 1)
    await chat.services.switch.set(user_id, "recap", True)
    await chat.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    await talk(chat, 1)
    await chat.services.business.set_chat_allowed(user_id, PARTNER_ID, True)
    await chat.services.settings.set_many(user_id, {"pro.trial_used": True, "pro.until": 1})
    await talk(chat, 1)
    assert await rows(chat) == []


async def test_a_database_failure_loses_nothing(chat: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await talk(chat, 1)
    with monkeypatch.context() as broken:
        broken.setattr(chat.services.recap.db, "session", lambda: (_ for _ in ()).throw(OSError("disk")))
        with pytest.raises(OSError):
            await chat.services.recap.save()
    assert [row.numbers["w"] for row in await rows(chat)] == [[1, 1]]


# ---------------------------------------------------------------------- privacy
async def test_wiping_and_clearing_erase_the_numbers(chat: App) -> None:
    user_id = await owner_user_id(chat)
    await talk(chat, 2)
    await chat.services.privacy.clear_archive(user_id)
    assert await rows(chat) == []
    await talk(chat, 2)
    await chat.services.recap.save()
    await talk(chat, 1)  # in the memory only
    await chat.services.privacy.wipe_user(user_id)
    assert await rows(chat) == []


async def test_old_days_are_removed(chat: App) -> None:
    user_id = await owner_user_id(chat)
    async with chat.services.db.session() as s:
        for ago in (recap_service.KEEP_DAYS + 2, 3):
            s.add(ChatDay(user_id=user_id, chat_id=PARTNER_ID, day=datetime.now(UTC).date() - timedelta(days=ago), numbers=day(1, 1)))
    await chat.services.retention.run()
    assert len(await rows(chat)) == 1


# ---------------------------------------------------------------------- the numbers of a week
def test_the_week_is_the_last_seven_days_and_is_compared_with_the_one_before() -> None:
    recap = build(week(day(3, 2), 14), TODAY)
    assert recap is not None
    assert (recap.days, recap.total, recap.before, recap.change, recap.streak) == (7, 35, 35, 0, 14)
    assert [number for _, number in recap.by_day] == [5] * 7


def test_the_first_days_are_not_called_a_week_and_have_nothing_to_compare_with() -> None:
    recap = build(week(day(3, 2), 3), TODAY)
    assert recap is not None and (recap.days, recap.start, recap.change) == (3, TODAY - timedelta(days=2), None)
    assert build(week(day(1, 1), 13), TODAY).change is None  # type: ignore[union-attr]
    assert build({}, TODAY) is None


def test_the_streak_goes_on_while_today_is_not_over() -> None:
    days = week(day(1, 1), 5)
    days[TODAY] = day(1, 0)
    assert build(days, TODAY).streak == 4  # type: ignore[union-attr]


def make(**changes: Any) -> Recap:
    begins = TODAY - timedelta(days=6)
    values: dict[str, Any] = {
        "days": 7, "start": begins, "end": TODAY, "written": (60, 40), "by_day": [(begins + timedelta(days=n), 14) for n in range(7)],
        "night": 0, "starts": (4, 3), "speed": (400.0, 500.0), "voices": 0, "voice_seconds": 0, "emoji": Counter({"😂": 3}),
        "streak": 7, "before": 100,
    }  # fmt: skip
    return Recap(**{**values, **changes})


TITLES: dict[str, dict[str, Any]] = {
    "voice": {"voices": 38, "voice_seconds": 3000},
    "night": {"night": 41},
    "tortoise": {"speed": (60.0, 3000.0)},
    "monologue": {"written": (90, 10)},
    "glued": {"speed": (20.0, 40.0), "written": (120, 100)},
    "ignore": {"speed": (5000.0, 9000.0)},
    "burst": {"by_day": [(TODAY - timedelta(days=n), 70 if n == 2 else 5) for n in range(7)]},
    "faster": {"before": 40},
    "quieter": {"before": 300},
    "emoji": {"emoji": Counter({"💀": 90})},
    "machine": {"written": (700, 500), "before": 1100},
    "friends": {"streak": 31},
    "wave": {"written": (51, 49)},
    "every_day": {},
    "rare": {"by_day": [(TODAY - timedelta(days=n), 50 if n in (2, 4) else 0) for n in range(7)]},
    "start": {"days": 3, "by_day": [(TODAY - timedelta(days=n), 33 if n < 3 else 0) for n in range(7)], "before": None},
    "quiet": {"by_day": [(TODAY - timedelta(days=n), 25 if n < 4 else 0) for n in range(7)]},
}


@pytest.mark.parametrize("key", TITLES)
def test_a_title_for_every_kind_of_week(key: str) -> None:
    assert make(**TITLES[key]).title()[0] == key


def test_every_title_has_its_words() -> None:
    for strings in LANGUAGES.values():
        assert {key.removeprefix("recap.title.") for key in strings if key.startswith("recap.title.")} == set(TITLES)
        assert {key.removeprefix("recap.why.") for key in strings if key.startswith("recap.why.")} == set(TITLES)


def test_emoji_are_found_whole_and_a_wall_of_them_is_cut() -> None:
    assert emojis("да 👍🏽 и 👨‍👩‍👧 ❤️ 5 # ©") == ["👍", "👨", "❤"]
    assert len(emojis("🔥" * 500)) == recap_service.EMOJI_IN_MESSAGE


# ---------------------------------------------------------------------- the picture
@pytest.mark.parametrize("lang", ["ru", "en"])
@pytest.mark.parametrize(
    ("recap", "names"),
    [
        (make(), ("Саша", "Марина")),
        (make(written=(0, 40), speed=(None, None), emoji=Counter(), starts=(0, 0), before=None), ("👻👻", "محمد")),
        (make(written=(999_999, 1), voices=99_999, voice_seconds=9_999_999, before=1), ("Ы" * 200, "W" * 200)),
        (make(days=1, written=(5, 5), by_day=[(TODAY - timedelta(days=n), 0 if n else 10) for n in range(7)], streak=0), ("", "")),
        (make(emoji=Counter({"🫠": 5}), starts=(1, 1)), ("𝓢𝓪𝓼𝓱𝓪", "Ґалаґан")),
    ],
)
def test_the_picture_is_drawn_for_any_names_and_numbers(lang: str, recap: Recap, names: tuple[str, str]) -> None:
    picture = Image.open(io.BytesIO(draw(Card(lang, recap, names))))
    assert picture.size == (1080, 1920)


def test_the_film_ends_with_the_whole_card() -> None:
    card = Card("ru", make(), ("Саша", "Марина"))
    assert paint(card, DONE).tobytes() == paint(card).tobytes() != paint(card, 1.0).tobytes()


async def test_the_film_is_real_and_has_no_sound(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    video, cover = await film(Card("ru", make(), ("Саша", "Марина")))
    (tmp_path / "film.mp4").write_bytes(video)
    probe = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,pix_fmt,nb_frames", "-of", "csv=p=0"]
    found = await asyncio.to_thread(subprocess.check_output, [*probe, str(tmp_path / "film.mp4")], text=True)
    assert found.split() == ["h264,720,1280,yuv420p,270"]
    assert max(Image.open(io.BytesIO(cover)).size) == 320
    monkeypatch.setattr(recap_film, "TIMEOUT", 0.3)
    with pytest.raises(FilmError):
        await film(Card("ru", make(), ("Саша", "Марина")))


def test_only_letters_the_font_has_are_drawn() -> None:
    assert drawable("Саша 👻") == "Саша" and drawable("𝓢𝓪𝓼𝓱𝓪") == "Sasha" and drawable("محمد") == ""


# ---------------------------------------------------------------------- the command
async def test_the_card_goes_to_the_chat_from_the_owner(chat: App) -> None:
    await talk(chat)
    await chat.owner_in_business_chat().send(".recap")
    (card_sent,) = cards(chat, PARTNER_ID)
    assert card_sent.business_connection_id == CONNECTION_ID
    assert not cards(chat, OWNER_ID)


async def test_without_the_film_the_picture_is_sent(chat: App, monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(card: Card) -> tuple[bytes, bytes]:
        raise FilmError("no")

    monkeypatch.setattr(recap_service, "film", broken)
    await talk(chat)
    await chat.owner_in_business_chat().send(".recap")
    assert [call.chat_id for call in chat.env.calls.all(SendPhoto)] == [PARTNER_ID]


async def test_the_film_waits_for_the_round_videos(chat: App) -> None:
    """Two films at once are too much for the memory of the server."""
    await talk(chat)
    async with chat.services.say.clips.slot:
        asking = asyncio.create_task(chat.services.recap.card("ru", make(), ("Саша", "Марина")))
        await asyncio.sleep(0.05)
        assert not asking.done()
    assert (await asking).moving


async def test_too_few_messages_are_said_to_the_owner_only(chat: App) -> None:
    await talk(chat, 1)
    await chat.owner_in_business_chat().send(".recap")
    assert not chat.env.calls.all(SendAnimation) and "Пока мало сообщений" in dm_texts(chat)[-1]
    await chat.owner_in_business_chat().send(".recap год")
    assert "Синтаксис" in dm_texts(chat)[-1]


# ---------------------------------------------------------------------- Sunday
async def test_on_sunday_the_owner_gets_the_busiest_chat_once(chat: App, sunday: None) -> None:
    await chat.env.user(MEMBER_ID).in_(MEMBER_ID, business=CONNECTION_ID).send("привет")
    await chat.partner_in_business_chat().send("привет")
    await fill(chat, day(5, 5))
    await fill(chat, day(1, 2), MEMBER_ID)
    assert await chat.services.recap.weekly() == 1
    (card_sent,) = cards(chat, OWNER_ID)
    assert "Марина" in card_sent.caption and not cards(chat, PARTNER_ID), "nothing goes to anybody by itself"
    assert await chat.services.recap.weekly() == 0


@pytest.mark.parametrize("moment", [SUNDAY - timedelta(days=1), SUNDAY - timedelta(hours=6), SUNDAY + timedelta(hours=3)])
async def test_not_at_another_time(chat: App, monkeypatch: pytest.MonkeyPatch, moment: datetime) -> None:
    set_clock(monkeypatch, moment)
    await chat.partner_in_business_chat().send("привет")
    await fill(chat, day(5, 5))
    assert await chat.services.recap.weekly() == 0


@pytest.mark.parametrize(
    "off", [{"recap.weekly": False}, {"notifications": False}, {"commands.disabled": ["recap"]}, {"pro.trial_used": True, "pro.until": 1}]
)
async def test_no_card_for_those_who_switched_it_off_or_have_not_paid(chat: App, sunday: None, off: dict[str, Any]) -> None:
    await chat.partner_in_business_chat().send("привет")
    await fill(chat, day(5, 5))
    await chat.services.settings.set_many(await owner_user_id(chat), off)
    assert await chat.services.recap.weekly() == 0 and not chat.env.calls.all(SendAnimation)


async def test_a_quiet_week_is_not_worth_a_message(chat: App, sunday: None) -> None:
    await chat.partner_in_business_chat().send("привет")
    await fill(chat, day(1, 1))
    assert await chat.services.recap.weekly() == 0


async def test_an_outage_puts_the_card_off_and_a_block_does_not(chat: App, sunday: None, monkeypatch: pytest.MonkeyPatch) -> None:
    await chat.partner_in_business_chat().send("привет")
    await fill(chat, day(5, 5))
    for error, told in ((TelegramNetworkError, ""), (TelegramForbiddenError, "2027-01-03")):

        async def failed(send: Any, error: Any = error, **_: Any) -> None:
            raise error(SendAnimation(chat_id=1, animation="x"), "no")

        monkeypatch.setattr(recap_service, "call_with_retry", failed)
        assert await chat.services.recap.weekly() == 0
        assert (await chat.services.settings.prefs(await owner_user_id(chat))).get("recap.told") == told


async def weekly_card(app: App) -> Any:
    await app.partner_in_business_chat().send("привет")
    await fill(app, day(5, 5))
    assert await app.services.recap.weekly() == 1
    return app.owner_dm().messages[-1]


async def test_the_button_sends_the_same_card_to_the_chat_once(chat: App, sunday: None) -> None:
    card = await weekly_card(chat)
    (send,) = [data for data in callback_buttons(card) if data.startswith("rc:send")]
    await press(chat, OWNER_ID, card, send)
    (card_sent,) = cards(chat, PARTNER_ID)
    assert card_sent.business_connection_id == CONNECTION_ID and card_sent.animation == card.animation.file_id
    assert not callback_buttons(chat.owner_dm().messages[-1])


async def test_the_button_of_somebody_elses_chat_does_nothing(chat: App, sunday: None) -> None:
    card = await weekly_card(chat)
    await press(chat, OWNER_ID, card, "rc:send:999999")
    assert not cards(chat, PARTNER_ID) and not cards(chat, 999999)


async def test_the_card_can_be_switched_off_and_on_again(chat: App, sunday: None) -> None:
    user_id = await owner_user_id(chat)
    card = await weekly_card(chat)
    await press(chat, OWNER_ID, card, "rc:off:0")
    assert (await chat.services.settings.prefs(user_id)).get("recap.weekly") is False
    await chat.owner.send("/menu")
    await press(chat, OWNER_ID, last_menu(chat), "f:recap:show")
    await press(chat, OWNER_ID, last_menu(chat), "f:recap:weekly")
    assert (await chat.services.settings.prefs(user_id)).get("recap.weekly") is True


def test_the_clock_of_these_tests_is_a_sunday_evening() -> None:
    here = SUNDAY.astimezone(ZoneInfo("Europe/Kyiv"))
    assert here.weekday() == 6 and here.hour in recap_service.WEEKLY_HOURS
