"""The longest names, lists and file names a person can have: every answer still fits into Telegram's limits."""

from __future__ import annotations

import html
import re

import pytest
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageCaption,
    EditMessageMedia,
    EditMessageText,
    SendAnimation,
    SendMessage,
    SendRichMessage,
)
from aiogram.types import (
    Document,
    InlineKeyboardMarkup,
    InputRichBlockAnimation,
    InputRichBlockButtons,
    InputRichBlockTable,
    InputRichMessage,
    RichMessageButton,
)
from pydantic import BaseModel
from sqlalchemy import select

from app.database.models import Chat, MediaFile
from app.services import banwords, bull_service, sound_service
from app.services.chat_modes import BAN
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.crawler import crawl
from tests.test_business import connect, owner_user_id

NAME = "<&" * 32  # 64 characters, the limit of Telegram; every one of them has to be escaped


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"admin_ids": [OWNER_ID]}


def visible(text: str | None) -> int:
    return len(html.unescape(re.sub(r"<[^>]+>", "", text or "")))


def too_much(content: InputRichMessage) -> list[str]:
    """The limits of rich messages."""
    letters, blocks, films, problems, stack = 0, 0, 0, [], [content]
    while stack:
        part = stack.pop()
        if isinstance(part, str):
            letters += len(part)  # service words like "paragraph" too: a little more than Telegram counts
        elif isinstance(part, list):
            stack.extend(part)
        elif isinstance(part, BaseModel):
            stack.extend(part.__dict__.values())
            blocks += type(part).__name__.startswith("InputRichBlock")
            films += isinstance(part, InputRichBlockAnimation)
        if isinstance(part, InputRichBlockButtons) and not 1 <= len(part.buttons) <= 8:
            problems.append(f"{len(part.buttons)} buttons in a row")
        elif isinstance(part, InputRichBlockTable) and max(map(len, part.cells)) > 20:
            problems.append("a table with more than 20 columns")
        elif isinstance(part, RichMessageButton) and len((part.callback_data or "").encode()) > 64:
            problems.append(f"button {part.callback_data}")
    if letters > 32_768 or blocks > 500 or films != 1:
        problems.append(f"{letters} characters, {blocks} blocks, {films} films")
    return problems


def too_long(app: App) -> list[str]:
    """What Telegram would refuse: https://core.telegram.org/bots/api."""
    found = []
    for call in app.env.calls:
        limit, text = 4096, None
        if rich := getattr(call, "rich_message", None):
            found += too_much(rich)
        elif isinstance(call, SendMessage | EditMessageText):
            text = call.text
        elif isinstance(call, SendAnimation | EditMessageCaption):
            limit, text = 1024, call.caption
        elif isinstance(call, EditMessageMedia):
            limit, text = 1024, call.media.caption
        elif isinstance(call, AnswerCallbackQuery):
            limit, text = 200, call.text
        if visible(text) > limit:
            found.append(f"{type(call).__name__}: {visible(text)} of {limit}: {text[:80]}")
        markup = getattr(call, "reply_markup", None)
        if isinstance(markup, InlineKeyboardMarkup):
            buttons = [button for row in markup.inline_keyboard for button in row]
            found += [f"button {b.callback_data}" for b in buttons if len((b.callback_data or "").encode()) > 64]
            found += [f"{len(buttons)} buttons"] if len(buttons) > 100 else []
    return found


async def fill(app: App) -> int:
    world = app.env.world
    chats = [world.chats[person] for person in (OWNER_ID, PARTNER_ID)] + [app.owner_in_business_chat().chat]
    for someone in [world.users[person] for person in (OWNER_ID, PARTNER_ID)] + chats:
        someone.first_name = someone.last_name = NAME
    await connect(app)
    user_id = await owner_user_id(app)
    settings = app.services.settings
    await settings.set(user_id, "sound.custom", [f"{n:02}{'ы' * 30}\tfile-{n}" for n in range(sound_service.MAX_SOUNDS)])
    await settings.set(user_id, "bull.custom", [f"{n}{'<' * 297}" for n in range(bull_service.MAX_CUSTOM)])
    await settings.set(user_id, "storage.enabled", True)
    await app.partner_in_business_chat().send("привет")
    async with app.services.db.session() as s:
        chats = range(9_000_000_000_000_000, 9_000_000_000_000_030)
        s.add_all(Chat(user_id=user_id, chat_id=n, chat_title=f"{NAME} {NAME}", chat_type="private") for n in chats)
    words = [f"{n:02}{'&' * 37}*" for n in range(banwords.MAX_WORDS)]
    await app.services.modes.set(user_id, PARTNER_ID, BAN, True, {"words": words, "count": 10**9})
    return user_id


@pytest.mark.parametrize("simple", [False, True], ids=["rich", "simple"])
@pytest.mark.parametrize("lang", ["ru", "en"])
async def test_every_screen_fits(app: App, lang: str, simple: bool) -> None:
    user_id = await fill(app)
    await app.services.settings.set(user_id, "lang", lang)
    await app.services.settings.set(user_id, "ui.simple", simple)
    app.env.calls.clear()
    chat = app.owner_in_business_chat()
    for command in (".ghost", ".stalk", ".print", ".bull list", ".sound list", ".ban", ".help", ".antidelete on"):
        app.services.dispatcher._last_use.clear()
        await chat.send(command)
    await app.partner_in_business_chat().send("&<" * 2048)
    for command in ("/admin", "/pro", "/settings", "/help", ".bull list", ".sound list", ".print", ".antichat", "/menu"):
        app.services.dispatcher._last_use.clear()
        await app.owner.send(command)
    assert any(f"{NAME} {NAME}" in (m.text or "") for m in app.owner_dm().messages), "the long name is really used"
    report = await crawl(app, OWNER_ID)
    assert not report.problems and len(report.pressed) > 100, "\n".join(report.problems)
    assert not (found := too_long(app)), "\n".join(found)
    assert app.env.calls.count(SendAnimation if simple else SendRichMessage)
    assert not app.env.calls.count(SendRichMessage if simple else SendAnimation), "every menu is of the chosen kind"


async def test_the_whole_list_of_phrases_is_shown(app: App) -> None:
    await fill(app)
    shown = len(app.owner_dm().messages)
    await app.owner.send(".bull list")
    answers = "\n".join(message.text or "" for message in app.owner_dm().messages[shown:])
    assert [n for n in range(bull_service.MAX_CUSTOM) if f"{n + 1}. {n}<" not in answers] == []


async def test_a_file_with_a_long_name_is_saved(app: App) -> None:
    await fill(app)
    name = "отчёт" * 100 + ".pdf"
    await app.partner_in_business_chat().send(
        None, fields={"document": Document(file_id="doc", file_unique_id="doc-1", file_name=name, mime_type="x/" + "y" * 300, file_size=5)}
    )
    async with app.services.db.session() as s:
        row = (await s.scalars(select(MediaFile))).one()
    assert row.file_name == name[:256]
