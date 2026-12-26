"""Start and stop of the real program: signals, an outage of Telegram, a wrong token, the webhook."""

from __future__ import annotations

import asyncio
import signal
import socket
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import aiohttp
import pytest

from app.config import ConfigError, load_settings
from app.database.database import Database
from tests import fake_api
from tests.fake_api import OWNER_ID, TOKEN, BotProcess, FakeApi, business_update, message_update

Start = Callable[..., Awaitable[BotProcess]]
WEBHOOK_SECRET = "a-long-enough-secret_1"
GATEWAY_PAGE = "<html><head><title>502 Bad Gateway</title></head><body><h1>502 Bad Gateway</h1></body></html>"


@pytest.fixture
async def api() -> AsyncIterator[FakeApi]:
    server = FakeApi()
    runner = await server.start()
    yield server
    await runner.cleanup()


@pytest.fixture
def bot_database(new_database: Callable[[str], str]) -> str:
    return new_database("bot")


@pytest.fixture
async def start(api: FakeApi, tmp_path: Path, bot_database: str) -> AsyncIterator[Start]:
    started: list[BotProcess] = []

    async def run(**settings: str) -> BotProcess:
        started.append(await BotProcess.start(api, tmp_path, **{"DATABASE_URL": bot_database, **settings}))
        return started[-1]

    yield run
    for bot in started:
        bot.kill()


async def test_a_stop_finishes_the_work_and_nothing_is_done_twice(api: FakeApi, start: Start) -> None:
    api.slow["sendRichMessage"] = 1.0
    bot = await start()
    api.updates.append(message_update(77, "/start"))
    await api.wait_for("sendRichMessage")
    code, output = await bot.stop()

    assert code == 0, output
    assert "Traceback" not in output and "GHOSTBOX stopped" in output
    assert TOKEN not in output
    assert [call.finished for call in api.of("sendRichMessage")] == [True], "the answer was being sent when the bot was stopped"
    assert api.calls[-1].method == "getUpdates" and api.calls[-1].data["offset"] == "78", "the handled update is confirmed at the end"

    before = len(api.of("sendRichMessage"))
    bot = await start()
    await api.wait_for("getUpdates", len(api.of("getUpdates")) + 3)
    assert (await bot.stop())[0] == 0
    assert len(api.of("sendRichMessage")) == before, "after the restart the same message is not answered again"


async def test_the_bot_makes_its_emoji_by_itself(api: FakeApi, start: Start) -> None:
    api.failures["getStickerSet"] = [(400, {"description": "Bad Request: STICKERSET_INVALID"})]
    api.failures["createNewStickerSet"] = [(400, {"description": "Bad Request: PEER_ID_INVALID"})]
    bot = await start(ADMIN_IDS=str(OWNER_ID))
    call = await api.wait_for("createNewStickerSet")
    assert (call.data["user_id"], call.data["name"]) == (str(OWNER_ID), "ghostbox1_by_ghostbox_test_bot")
    await api.wait_for("getUpdates")
    code, log = await bot.stop()
    assert code == 0 and "Traceback" not in log, "a refusal does not disturb the bot"


async def test_an_update_that_came_during_the_stop_waits_for_the_next_start(api: FakeApi, start: Start) -> None:
    api.slow["sendRichMessage"] = 1.0
    bot = await start()
    api.updates.append(message_update(77, "/start"))
    await api.wait_for("sendRichMessage")
    bot.process.terminate()
    await asyncio.sleep(0.3)
    api.updates.append(message_update(78, "/start"))
    assert (await bot.result())[0] == 0
    assert [update["update_id"] for update in api.updates] == [78], "not lost, not handled"
    bot = await start()
    await api.wait_for("sendRichMessage", 2, finished=True)
    assert (await bot.stop())[0] == 0


async def test_the_bot_starts_by_itself_when_telegram_comes_back(api: FakeApi, start: Start) -> None:
    api.failures["getMe"] += [(502, {}), (429, {"parameters": {"retry_after": 1}})]
    api.failures["setMyCommands"] += [(429, {"parameters": {"retry_after": 3600}})]
    api.failures["deleteWebhook"] += [(500, {})]
    api.failures["getUpdates"] += [(502, {})]
    api.updates.append(message_update(5, "/start"))
    bot = await start()
    await api.wait_for("sendRichMessage", finished=True)
    code, output = await bot.stop(signal.SIGINT)  # Ctrl+C
    assert code == 0 and "Traceback" not in output, output
    assert "Telegram is not available" in output


async def test_a_web_page_instead_of_an_answer_is_an_outage(api: FakeApi, start: Start) -> None:
    """The servers in front of Telegram answer so when the Bot API itself is down."""
    for method in ("getMe", "deleteWebhook", "getUpdates", "getBusinessConnection", "sendMessage"):
        api.failures[method] += [(502, GATEWAY_PAGE)]
    api.updates.append(business_update(5, ".help", owner=1001, chat=5000, sender=1001))
    bot = await start()
    answer = await api.wait_for("sendMessage", finished=True)
    code, output = await bot.stop()
    assert code == 0 and "Traceback" not in output, output
    assert "Telegram is not available" in output and "<html>" not in output
    assert answer.data["chat_id"] == "1001" and ".help" in answer.data["text"], "the command was answered all the same"
    assert not any(api.failures.values()), "every request was made again after the page"


def unreadable(update_id: int, text: str) -> dict[str, Any]:
    """Telegram has got a new kind of messages, and aiogram does not know it yet."""
    update = message_update(update_id, text)
    update["message"]["forward_origin"] = {"type": "from_mars", "date": 1}
    return update


async def test_an_update_that_cannot_be_read_does_not_stop_the_others(api: FakeApi, start: Start) -> None:
    api.updates += [unreadable(5, "личные слова"), message_update(6, "/start"), unreadable(7, "личные слова")]
    bot = await start()
    await api.wait_for("sendRichMessage", finished=True)
    async with asyncio.timeout(10):
        while api.updates:  # the last one is confirmed as well, or it would come again and again
            await asyncio.sleep(0.05)
    code, output = await bot.stop()
    assert code == 0 and "Traceback" not in output, output
    assert "update 5 is skipped" in output and "forward_origin" in output
    assert "личные слова" not in output, "private messages are not for the log"
    assert len(api.of("sendRichMessage")) == 1


async def test_a_wrong_token_is_explained(api: FakeApi, start: Start) -> None:
    api.failures["getMe"] += [(401, {"description": "Unauthorized"})]
    code, output = await (await start()).result()
    assert code == 1
    assert "BOT_TOKEN" in output and "@BotFather" in output
    assert "Traceback" not in output and TOKEN not in output


def at_most(monkeypatch: pytest.MonkeyPatch, handlers: int) -> None:
    """The bot runs with a smaller limit of updates that are handled at the same time."""
    runner = fake_api.RUNNER.replace("from app.main import main; main()", f"import app.main as m; m.HANDLERS_LIMIT = {handlers}; m.main()")
    assert runner != fake_api.RUNNER
    monkeypatch.setattr(fake_api, "RUNNER", runner)


def everyone_was_answered_once(api: FakeApi, people: range) -> bool:
    return Counter(int(call.data["chat_id"]) for call in api.of("sendRichMessage")) == Counter(people)


async def test_a_crowd_is_served_in_portions(api: FakeApi, start: Start, monkeypatch: pytest.MonkeyPatch) -> None:
    at_most(monkeypatch, handlers=3)
    api.slow["sendRichMessage"] = 0.2
    people = range(2001, 2013)
    api.updates += [message_update(number, "/start", person) for number, person in enumerate(people, 1)]
    bot = await start()
    await api.wait_for("sendRichMessage", len(people), finished=True)
    code, output = await bot.stop()
    assert code == 0 and "Traceback" not in output, output
    assert everyone_was_answered_once(api, people)
    assert api.most_at_once["sendRichMessage"] == 3


async def test_nothing_is_lost_or_doubled_in_a_backlog(api: FakeApi, start: Start, bot_database: str) -> None:
    """The bot was away for a while: messages of all chats come at once, and the settings are still there."""
    owners = (1001, 1002, 1003)
    api.updates += [business_update(n, ".antidelete on", owner=owner, chat=5000, sender=owner) for n, owner in enumerate(owners, 1)]
    bot = await start()
    await api.wait_for("deleteBusinessMessages", len(owners), finished=True)
    assert (await bot.stop())[0] == 0

    expected = [(owners[n % 3], 5000 + n % 10, 100 + n, f"сообщение {n}") for n in range(400)]
    api.updates += [business_update(number, text, owner=owner, chat=chat) for owner, chat, number, text in expected]
    bot = await start()
    query = "select u.telegram_id, m.chat_id, m.message_id, m.text from messages m join users u on u.id = m.user_id order by m.message_id"
    db = Database(bot_database)

    async def saved() -> list[tuple[Any, ...]]:
        async with db.engine.connect() as connection:
            return [tuple(row) for row in await connection.exec_driver_sql(query)]

    async with asyncio.timeout(20):
        while len(await saved()) < len(expected):
            await asyncio.sleep(0.1)
    code, output = await bot.stop()
    assert code == 0 and "Traceback" not in output, output
    assert await saved() == expected
    await db.dispose()


@pytest.fixture
async def webhook(api: FakeApi, start: Start) -> AsyncIterator[tuple[BotProcess, Callable[..., Awaitable[int]]]]:
    """The bot in webhook mode and a function that sends it an update the way Telegram does (or a stranger with another secret)."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    settings = {"WEBHOOK_URL": "https://bot.example", "WEBHOOK_SECRET": WEBHOOK_SECRET}
    bot = await start(**settings, WEBHOOK_HOST="127.0.0.1", WEBHOOK_PORT=str(port))
    hook = (await api.wait_for("setWebhook", finished=True)).data
    assert (hook["url"], hook["secret_token"]) == ("https://bot.example/telegram/webhook", WEBHOOK_SECRET)

    async with aiohttp.ClientSession(f"http://127.0.0.1:{port}") as http:

        async def deliver(update: dict[str, Any], secret: str | None = WEBHOOK_SECRET) -> int:
            headers = {"X-Telegram-Bot-Api-Secret-Token": secret} if secret else {}
            async with http.post("/telegram/webhook", json=update, headers=headers) as response:
                return response.status

        async with asyncio.timeout(10):
            while True:
                try:
                    assert await deliver(message_update(1, "/start"), secret=None) == 401
                    break
                except aiohttp.ClientConnectionError:
                    await asyncio.sleep(0.05)
        yield bot, deliver


async def test_webhook_takes_only_what_telegram_signed_and_finishes_the_work(api: FakeApi, webhook) -> None:  # type: ignore[no-untyped-def]
    bot, deliver = webhook
    api.slow["sendRichMessage"] = 1.0
    assert await deliver(unreadable(1, "личные слова")) == 200
    assert await deliver(message_update(1, "/start"), secret="guess") == 401
    assert not api.of("sendRichMessage")
    assert await deliver(message_update(2, "/start")) == 200
    await api.wait_for("sendRichMessage")
    code, output = await bot.stop()
    assert code == 0 and "Traceback" not in output and "личные слова" not in output, output
    assert [call.finished for call in api.of("sendRichMessage")] == [True]


@pytest.fixture
def few_handlers(monkeypatch: pytest.MonkeyPatch) -> None:
    at_most(monkeypatch, handlers=3)


async def test_a_crowd_at_the_webhook_is_served_in_portions(few_handlers: None, api: FakeApi, webhook) -> None:  # type: ignore[no-untyped-def]
    bot, deliver = webhook
    api.slow["sendRichMessage"] = 0.2
    people = range(2001, 2013)
    updates = [message_update(number, "/start", person) for number, person in enumerate(people, 2)]
    assert await asyncio.gather(*map(deliver, updates)) == [200] * len(people)
    await api.wait_for("sendRichMessage", len(people), finished=True)
    code, output = await bot.stop()
    assert code == 0 and "Traceback" not in output, output
    assert everyone_was_answered_once(api, people)
    assert api.most_at_once["sendRichMessage"] == 3


@pytest.mark.parametrize(
    "settings",
    [
        {"webhook_url": "https://bot.example"},
        {"webhook_url": "https://bot.example", "webhook_secret": "short"},
        {"webhook_url": "https://bot.example", "webhook_secret": "пробелы и кириллица нельзя"},
        {"webhook_url": "http://bot.example", "webhook_secret": "a-long-enough-secret_1"},
    ],
)
def test_an_unsafe_webhook_is_refused_at_the_start(settings: dict[str, str]) -> None:
    with pytest.raises(ConfigError, match="WEBHOOK_") as error:
        load_settings(bot_token=TOKEN, **settings)
    assert settings.get("webhook_secret", TOKEN) not in str(error.value), "the value itself is never shown"
