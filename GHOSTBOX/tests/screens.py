"""What a person reads and can press in a message, whatever kind of message it is: a text, a film with a caption or a rich menu."""

from __future__ import annotations

from typing import Any

from aiogram.test.actors import _buttons_of
from aiogram.types import InlineKeyboardButton, Message, RichMessageButton

from tests.conftest import OWNER_ID, App

Button = InlineKeyboardButton | RichMessageButton


def _words(value: Any) -> str:
    """Rich text without its formatting."""
    if value is None or isinstance(value, str):
        return value or ""
    if isinstance(value, list):
        return "".join(map(_words, value))
    return _words(value.text)


def _lines(blocks: list[Any]) -> list[str]:
    lines: list[str] = []
    for block in blocks:
        match block.type:
            case "table":
                lines += [": ".join(_words(cell.text) for cell in row) for row in block.cells]
            case "list":
                lines += [f"• {line}" for item in block.items for line in _lines(item.blocks)]
            case "details":
                lines += [_words(block.summary), *_lines(block.blocks)]
            case "blockquote":
                lines += _lines(block.blocks)
            case "buttons" | "animation" | "anchor":
                pass
            case _:
                lines.append(_words(block.text))
    return lines


def text_of(message: Message) -> str:
    if message.rich_message:
        return "\n".join(_lines(message.rich_message.blocks))
    return message.text or message.caption or ""


def buttons_of(message: Message) -> list[Button]:
    return list(_buttons_of(message))


def button(message: Message, text_part: str) -> Button:
    for item in buttons_of(message):
        if text_part in item.text:  # type: ignore[operator]
            return item
    raise AssertionError(f"no button containing {text_part!r}: {[b.text for b in buttons_of(message)]}")


def button_for(message: Message, data: str) -> Button:
    """The button with this callback data."""
    for item in buttons_of(message):
        if item.callback_data == data:
            return item
    raise AssertionError(f"no button {data!r}: {[b.callback_data for b in buttons_of(message)]}")


def is_menu(message: Message) -> bool:
    return bool(message.rich_message or message.animation)


def last_menu(app: App, user_id: int = OWNER_ID) -> Message:
    """The menu on the screen of this person: hints and notices may stand under it."""
    return next(message for message in reversed(app.env.chat(user_id).messages) if is_menu(message))


def menu_text(app: App, user_id: int = OWNER_ID) -> str:
    return text_of(last_menu(app, user_id))
