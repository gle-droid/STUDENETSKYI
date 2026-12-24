"""A small Telegram Bot API over real HTTP, for tests that run the whole bot as a separate program (`python -m app`)."""

from __future__ import annotations

import asyncio
import os
import signal
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aiogram.types import BotFullInfo
from aiohttp import web

TOKEN = "4242424242:TEST-TOKEN-FOR-GHOSTBOX-INTEGRATION-OK"
BASE_DIR = Path(__file__).resolve().parent.parent
# The same entry point as `python -m app`, but the local .env with the real keys is out of reach.
RUNNER = "from app.config import Settings; Settings.model_config['env_file'] = None; from app.main import main; main()"
ME = {
    **{name: False for name, info in BotFullInfo.model_fields.items() if info.is_required()},
    "id": 4242424242,
    "is_bot": True,
    "first_name": "GHOSTBOX",
    "username": "ghostbox_test_bot",
    "can_connect_to_business": True,
    "can_read_all_group_messages": True,
}
OWNER_ID = 1001


def person(user_id: int) -> dict[str, Any]:
    return {"id": user_id, "is_bot": False, "first_name": "Олег", "language_code": "ru"}


def message_update(update_id: int, text: str, sender: int = OWNER_ID) -> dict[str, Any]:
    chat = {"id": sender, "type": "private", "first_name": "Олег"}
    message = {"message_id": update_id, "date": int(time.time()), "chat": chat, "from": person(sender), "text": text}
    if text.startswith("/"):
        message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text)}]
    return {"update_id": update_id, "message": message}


def business_update(update_id: int, text: str, *, owner: int, chat: int, sender: int | None = None) -> dict[str, Any]:
    """A message in a chat of `owner`, who has connected the bot. The other person writes it unless `sender` says otherwise."""
    message = message_update(update_id, text, sender or chat)["message"]
    message |= {"chat": {"id": chat, "type": "private", "first_name": "Марина"}, "business_connection_id": f"bc-{owner}"}
    return {"update_id": update_id, "business_message": message}


def business_connection(connection_id: str) -> dict[str, Any]:
    owner = int(connection_id.removeprefix("bc-"))
    rights = {"can_reply": True, "can_read_messages": True, "can_delete_sent_messages": True, "can_delete_all_messages": True}
    state = {"user_chat_id": owner, "date": int(time.time()), "is_enabled": True, "can_reply": True, "rights": rights}
    return {"id": connection_id, "user": person(owner), **state}


@dataclass
class Call:
    method: str
    data: dict[str, str]
    finished: bool = False  # the bot waited for the answer


@dataclass
class FakeApi:
    calls: list[Call] = field(default_factory=list)
    updates: list[dict[str, Any]] = field(default_factory=list)
    slow: dict[str, float] = field(default_factory=dict)  # method -> seconds before the answer
    # method -> what the next requests get instead of an answer: the status and the fields of the error, or a web page
    failures: dict[str, list[tuple[int, dict[str, Any] | str]]] = field(default_factory=lambda: defaultdict(list))
    most_at_once: Counter[str] = field(default_factory=Counter)  # method -> how many requests were open at the same time
    url: str = ""
    _open: Counter[str] = field(default_factory=Counter)
    _changed: asyncio.Event = field(default_factory=asyncio.Event)

    async def start(self) -> web.AppRunner:
        app = web.Application(client_max_size=60 * 2**20)
        app.router.add_route("*", "/bot{token}/{method}", self._handle)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        self.url = f"http://127.0.0.1:{runner.addresses[0][1]}"
        return runner

    async def _handle(self, request: web.Request) -> web.Response:
        method = request.match_info["method"]
        data = {key: value for key, value in (await request.post()).items() if isinstance(value, str)}
        call = Call(method, data)
        self.calls.append(call)
        self._changed.set()
        if self.failures[method]:
            status, body = self.failures[method].pop(0)
            if isinstance(body, str):
                return web.Response(text=body, status=status, content_type="text/html")
            return web.json_response({"ok": False, "error_code": status, "description": "failure", **body}, status=status)
        if method == "getUpdates":
            result: Any = await self._get_updates(data)
        else:
            self._open[method] += 1
            self.most_at_once[method] = max(self.most_at_once[method], self._open[method])
            await asyncio.sleep(self.slow.get(method, 0))
            self._open[method] -= 1
            result = self._result(method, data)
        call.finished = True
        self._changed.set()
        return web.json_response({"ok": True, "result": result})

    async def _get_updates(self, data: dict[str, str]) -> list[dict[str, Any]]:
        self.updates = [u for u in self.updates if u["update_id"] >= int(data.get("offset", 0))]  # the earlier ones are confirmed
        if not self.updates:
            await asyncio.sleep(min(float(data.get("timeout", 0)), 0.2))
        return self.updates[: int(data.get("limit", 100))]

    def _result(self, method: str, data: dict[str, str]) -> Any:
        if method == "getMe":
            return ME
        if method == "getBusinessConnection":
            return business_connection(data["business_connection_id"])
        if method.startswith(("send", "edit")) and method != "sendChatAction":
            chat = {"id": int(data["chat_id"]), "type": "private", "first_name": "Олег"}
            message = {"message_id": 1000 + len(self.calls), "date": int(time.time()), "chat": chat, "from": ME}
            if method == "sendAnimation":
                return {**message, "animation": {"file_id": "a", "file_unique_id": "a", "width": 1, "height": 1, "duration": 1}}
            if "rich_message" in data:
                return {**message, "rich_message": {"blocks": []}}
            return {**message, "text": data.get("text", "")}
        return True

    # ------------------------------------------------------------------ what happened
    def of(self, method: str) -> list[Call]:
        return [call for call in self.calls if call.method == method]

    async def wait_for(self, method: str, count: int = 1, *, finished: bool = False) -> Call:
        async with asyncio.timeout(20):
            while True:
                found = [call for call in self.of(method) if call.finished or not finished]
                if len(found) >= count:
                    return found[count - 1]
                self._changed.clear()
                await self._changed.wait()


@dataclass
class BotProcess:
    """The bot as the server runs it. Only the given settings reach it."""

    process: asyncio.subprocess.Process
    started: float

    @classmethod
    async def start(cls, api: FakeApi, folder: Path, **settings: str) -> BotProcess:
        env = {
            "PATH": os.environ["PATH"],
            "PYTHONUNBUFFERED": "1",
            "BOT_TOKEN": TOKEN,
            "TELEGRAM_API_SERVER": api.url,
            "STORAGE_DIR": str(folder / "storage"),
            "LOG_DIR": str(folder / "logs"),
            "AI_PROVIDER": "none",
            "REQUIRED_CHANNEL": "",
            **settings,
        }
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-c", RUNNER, cwd=BASE_DIR, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        return cls(process, time.monotonic())

    async def stop(self, sig: signal.Signals = signal.SIGTERM) -> tuple[int, str]:
        """Exit code and everything the bot has printed."""
        if self.process.returncode is None:
            self.process.send_signal(sig)
        return await self.result()

    async def result(self) -> tuple[int, str]:
        output, _ = await asyncio.wait_for(self.process.communicate(), timeout=30)
        assert self.process.returncode is not None
        return self.process.returncode, output.decode()

    def kill(self) -> None:
        if self.process.returncode is None:
            self.process.kill()
