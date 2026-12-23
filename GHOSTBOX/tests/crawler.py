"""A robot that presses every inline button it can reach and watches for anything that breaks.

Used by the button tests: it starts from a few messages, presses each callback button once,
collects the buttons of whatever appeared, and goes on until nothing new is left.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field

from aiogram.methods import AnswerCallbackQuery
from aiogram.test.world import QueryKind
from aiogram.types import CallbackQuery, Message, Update

from app.i18n import LANGUAGES
from tests.conftest import App

# Pressed after everything else: they delete data or switch things off for the rest of the walk.
DESTRUCTIVE = ("s:wipe", "s:reset", "s:clear", "s:modes_off", "ch:clear", "n:close", "snd:clear", "ch:mode")
GENERIC_ERRORS = {table["err.generic"] for table in LANGUAGES.values()}


@dataclass
class Report:
    pressed: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


class ErrorLog(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.ERROR)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        error = f": {record.exc_info[1]!r}" if record.exc_info else ""
        self.lines.append(f"{record.name}: {record.getMessage()}{error}")


async def press(app: App, user_id: int, message: Message, data: str) -> list[AnswerCallbackQuery]:
    """Deliver a button press with any callback data (real clients can send stale or forged data too)."""
    world = app.env.world
    query_id = world.next_query_id(QueryKind.CALLBACK)
    user = app.env.user(user_id)
    query = CallbackQuery(id=query_id, from_user=user.user.as_user(), chat_instance=str(user_id), message=message, data=data)
    await app.env.feed(Update(update_id=user._next_update_id(), callback_query=query))
    return [call for call in app.env.calls.all(AnswerCallbackQuery) if call.callback_query_id == query_id]


def callback_buttons(message: Message) -> list[str]:
    if message.reply_markup is None or not hasattr(message.reply_markup, "inline_keyboard"):
        return []
    return [b.callback_data for row in message.reply_markup.inline_keyboard for b in row if b.callback_data]


async def crawl(app: App, user_id: int, limit: int = 400) -> Report:
    report = Report()
    errors = ErrorLog()
    logging.getLogger().addHandler(errors)
    seen: set[str] = set()
    queue: deque[tuple[int, str]] = deque()
    last: deque[tuple[int, str]] = deque()
    chat = app.env.chat(user_id)

    def collect() -> None:
        for message in list(chat.messages):
            for data in callback_buttons(message):
                if data not in seen:
                    seen.add(data)
                    (last if data.startswith(DESTRUCTIVE) else queue).append((message.message_id, data))

    try:
        collect()
        while (queue or last) and len(report.pressed) < limit:
            message_id, data = (queue or last).popleft()
            message = next((m for m in chat.messages if m.message_id == message_id), None) or chat.messages[-1]
            errors.lines.clear()
            answers = await press(app, user_id, message, data)
            report.pressed.append(data)
            if errors.lines:
                report.problems.append(f"{data}: logged {errors.lines[:2]}")
            if not answers:
                report.problems.append(f"{data}: the button keeps spinning (no answerCallbackQuery)")
            elif any((a.text or "") in GENERIC_ERRORS for a in answers):
                report.problems.append(f"{data}: generic error alert")
            collect()
    finally:
        logging.getLogger().removeHandler(errors)
    if queue or last:
        report.problems.append(f"stopped at {limit} presses, {len(queue) + len(last)} left")
    return report
