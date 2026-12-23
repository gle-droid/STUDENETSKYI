"""Open questions in Redis (REDIS_URL): kept over a restart of the bot, and an outage of Redis does not stop the bot."""

from __future__ import annotations

import asyncio
import shutil
import socket
import subprocess
import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiogram.fsm.storage.base import StorageKey

from app.handlers.states import GhostInput
from app.integrations import redis_storage
from app.integrations.redis_storage import DialogStorage

KEY = StorageKey(bot_id=1, chat_id=2, user_id=3)
DATA = {"chat_id": 2002, "until": 1.5, "text": "вопрос"}


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
def server(tmp_path: Path) -> Iterator[SimpleNamespace]:
    """A real Redis that can be stopped and started again."""
    if shutil.which("redis-server") is None:
        pytest.skip("redis-server is not installed")
    port, running = free_port(), []

    def start() -> None:
        command = ["redis-server", "--port", str(port), "--bind", "127.0.0.1", "--dir", str(tmp_path), "--save", ""]
        running.append(subprocess.Popen(command, stdout=subprocess.DEVNULL))
        for _ in range(100):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    return
            time.sleep(0.02)

    def stop() -> None:
        for process in running:
            process.kill()
            process.wait()

    start()
    yield SimpleNamespace(url=f"redis://127.0.0.1:{port}/0", start=start, stop=stop)
    stop()


@pytest.fixture
async def connect() -> AsyncIterator[Callable[[str], DialogStorage]]:
    opened: list[DialogStorage] = []

    def create(url: str) -> DialogStorage:
        opened.append(DialogStorage.connect(url))
        return opened[-1]

    yield create
    for storage in opened:
        await storage.close()


async def ask(storage: DialogStorage) -> None:
    await storage.set_state(KEY, GhostInput.reply)
    await storage.set_data(KEY, DATA)


async def asked(storage: DialogStorage) -> tuple[str | None, dict[str, object]]:
    return await storage.get_state(KEY), await storage.get_data(KEY)


async def test_a_question_outlives_the_bot_and_redis_may_be_away(server, connect, monkeypatch, caplog) -> None:  # type: ignore[no-untyped-def]
    await ask(connect(server.url))
    storage = connect(server.url)  # the bot after a restart
    assert await asked(storage) == ("GhostInput:reply", DATA)

    server.stop()
    assert await asked(storage) == (None, {}), "unknown for now, but no error"
    await ask(storage)
    assert await asked(storage) == ("GhostInput:reply", DATA), "a new question works without Redis"
    assert caplog.text.count("Redis does not answer") == 1

    server.start()
    monkeypatch.setattr(storage, "_down_until", 0.0)  # the pause is over
    await storage.set_state(KEY, None)
    await storage.set_data(KEY, {"a": 1})
    assert await asked(connect(server.url)) == (None, {"a": 1}), "Redis is used again"


async def test_a_silent_redis_costs_one_short_wait(connect, monkeypatch, caplog) -> None:  # type: ignore[no-untyped-def]
    """It takes connections and never answers. A hundred updates must not wait one after another."""
    monkeypatch.setitem(redis_storage.CONNECTION, "socket_timeout", 0.2)
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen(200)
        storage = connect(f"redis://127.0.0.1:{silent.getsockname()[1]}/0")
        started = time.monotonic()
        assert await asyncio.gather(*(storage.get_state(KEY) for _ in range(100))) == [None] * 100
        first = time.monotonic() - started
        for _ in range(100):
            await ask(storage)
        assert await asked(storage) == ("GhostInput:reply", DATA)
        assert first < 2 and time.monotonic() - started - first < 0.5
        assert caplog.text.count("Redis does not answer") == 1
