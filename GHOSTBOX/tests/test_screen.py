"""Menu screens: the layout of a text as rich blocks, and the ways to show a screen when Telegram, the app or an old menu objects."""

from __future__ import annotations

from pathlib import Path

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import (
    DeleteMessage,
    EditMessageCaption,
    EditMessageMedia,
    EditMessageText,
    SendAnimation,
    SendMessage,
    SendPhoto,
    SendRichMessage,
)
from aiogram.types import FSInputFile, InputRichBlockAnimation, Message, TelegramObject

from app.commands.registry import Category
from app.i18n import LANGUAGES, count, number
from app.keyboards.common import btn
from app.ui.banners import FILMS, BannerStore
from app.ui.rich import text_blocks
from app.ui.screen import Fold, Screen
from app.utils.formatting import human_size, one_line
from tests.conftest import OWNER_ID, App
from tests.screens import buttons_of, last_menu, text_of

SCREENS = {
    *("main", "functions", "help", "profile", "settings", "privacy", "tasks", "business", "ai_settings", "archive"),
    *("pro", "donate", "subscribe", "admin"),
    *(category.value for category in Category),
}
HELLO = Screen("main", "<b>Привет</b>\n\nЭто меню", [[btn("Дальше", "n:help")]])


def plain(value: object) -> object:
    """A block as simple data, without the fields that are not set."""
    return value.model_dump(exclude_none=True, exclude_defaults=False) if isinstance(value, TelegramObject) else value


# ---------------------------------------------------------------------- texts
def test_a_text_becomes_blocks_line_by_line() -> None:
    text = (
        "<b>👻 Заголовок</b>\n\nАбзац с <code>.roll</code> и <b>жирным</b>\n\n• раз\n• <b>два</b> — слово\n\n1. первый\n2. второй\n\n"
        "Pro\tдо 14.01.2027\nИИ\t<b>3</b> из 30\n\n<b>Второй</b>\n<i>мелко и серо</i>\n<blockquote>цитата</blockquote>"
    )
    blocks = [plain(block) for block in text_blocks(text)]
    kinds = ["heading", "paragraph", "list", "list", "table", "heading", "footer", "blockquote"]
    assert [block["type"] for block in blocks] == kinds
    heading, paragraph, bullets, numbers, table, second, note, quote = blocks
    assert (heading["text"], heading["size"], second["size"]) == ("👻 Заголовок", 3, 4)
    assert paragraph["text"] == ["Абзац с ", {"type": "code", "text": ".roll"}, " и ", {"type": "bold", "text": "жирным"}]
    assert [item["blocks"][0]["text"] for item in bullets["items"]] == ["раз", [{"type": "bold", "text": "два"}, " — слово"]]
    assert [(item["value"], item["blocks"][0]["text"]) for item in numbers["items"]] == [(1, "первый"), (2, "второй")]
    assert [[cell["text"] for cell in row] for row in table["cells"]] == [
        ["Pro", "до 14.01.2027"],
        ["ИИ", [{"type": "bold", "text": "3"}, " из 30"]],
    ]
    assert note["text"] == "мелко и серо", "the footer is small and grey already"
    assert quote["blocks"][0]["text"] == "цитата"


def test_the_header_of_a_table_starts_with_a_tab() -> None:
    (table,) = text_blocks("\tсегодня\tвсего\nПодписки\t1\t20")
    header, row = plain(table)["cells"]
    assert [cell.get("text") for cell in header] == [None, "сегодня", "всего"] and all(cell["is_header"] for cell in header)
    assert [cell["align"] for cell in row] == ["left", "right", "right"] and not any("is_header" in cell for cell in row)


@pytest.mark.parametrize("name", ["1. Работа", "• точка", "<b>жирный</b>", "a\tb", "x\ny", "<i>", "&lt;"])
def test_a_strange_name_of_a_chat_stays_a_name(name: str) -> None:
    (heading,) = text_blocks(f"<b>{one_line(name)}</b>")
    assert plain(heading) == {"type": "heading", "text": " ".join(name.split()), "size": 3}


def test_the_fields_of_a_link() -> None:
    (paragraph,) = text_blocks('Канал <a href="https://t.me/x?a=1&amp;b=2">тут</a>')
    assert plain(paragraph)["text"][1] == {"type": "url", "text": "тут", "url": "https://t.me/x?a=1&b=2"}


@pytest.mark.parametrize("open_", [False, True])
def test_an_ordinary_menu_has_the_same_text_and_buttons(open_: bool) -> None:
    fold = Fold("<b>Подробно</b>\nтак и так", more="m", less="l", is_open=open_)
    screen = Screen("main", "<b>Имя</b>\n\nPro\tдо 1 мая\n\tдень\tвсего", ["Группа", [btn("a", "a"), btn("b", "b")]], fold)
    keyboard = screen.keyboard("ru")
    assert keyboard is not None
    assert [[b.callback_data for b in row] for row in keyboard.inline_keyboard] == [["l" if open_ else "m"], ["a", "b"]]
    assert screen.caption == ("<b>Имя</b>\n\n<b>Подробно</b>\nтак и так" if open_ else "<b>Имя</b>\n\nPro: до 1 мая\nдень / всего")


def test_numbers_are_written_as_people_write_them() -> None:
    assert [count("ru", "day", n) for n in (1, 2, 5, 11, 12, 21, 22, 111)] == [
        *("1 день", "2 дня", "5 дней", "11 дней", "12 дней", "21 день", "22 дня", "111 дней")
    ]
    assert [count("en", "day", n) for n in (0, 1, 21)] == ["0 days", "1 day", "21 days"]
    assert (number("ru", 1234567), number("en", 1234567)) == ("1\N{NO-BREAK SPACE}234\N{NO-BREAK SPACE}567", "1,234,567")
    assert [human_size(size, "ru") for size in (0, 1023, 1536, 250 * 2**20, 3 * 2**30)] == ["0 Б", "1023 Б", "1.5 КБ", "250 МБ", "3.0 ГБ"]
    assert human_size(2048, "en") == "2.0 KB"


# ---------------------------------------------------------------------- films
def test_every_screen_has_a_film_in_every_language() -> None:
    films = {lang: {key: BannerStore().path(key, lang) for key in SCREENS} for lang in LANGUAGES}
    assert not [(lang, key) for lang, paths in films.items() for key, path in paths.items() if path is None]
    used = {path for paths in films.values() for path in paths.values()}
    assert used == set(FILMS.iterdir()), "no file is left over"
    assert max(path.stat().st_size for path in used if path) < 2**20, "it has to appear at once on a phone"


# ---------------------------------------------------------------------- showing
def film_of(call: SendRichMessage | EditMessageText) -> object:
    assert call.rich_message is not None and call.rich_message.blocks
    first = call.rich_message.blocks[0]
    assert isinstance(first, InputRichBlockAnimation)
    return first.animation.media


async def show(app: App, screen: Screen = HELLO, edit: Message | None = None) -> Message:
    message = await app.services.ui.show(OWNER_ID, "ru", screen, edit=edit)
    assert message is not None
    return message


async def test_a_film_is_uploaded_once(app: App) -> None:
    await show(app)
    await show(app)
    first, second = app.env.calls.all(SendRichMessage)
    assert isinstance(film_of(first), FSInputFile) and isinstance(film_of(second), str)
    # Telegram does not know the file any more, for example after a change of the token.
    app.env.on(SendRichMessage).raises(TelegramBadRequest, "Bad Request: wrong file identifier/HTTP URL specified", times=1)
    await show(app)
    assert [type(film_of(call)) for call in app.env.calls.all(SendRichMessage)[2:]] == [str, FSInputFile]


async def test_a_refused_rich_message_becomes_an_ordinary_one(app: App) -> None:
    app.env.on(SendRichMessage).raises(TelegramBadRequest, "Bad Request: RICH_MESSAGE_INVALID")
    menu = await show(app)
    assert menu.animation and text_of(menu) == "Привет\n\nЭто меню" and [b.text for b in buttons_of(menu)] == ["Дальше"]
    app.env.on(SendAnimation).raises(TelegramBadRequest, "Bad Request: VIDEO_FILE_INVALID")
    menu = await show(app)
    assert menu.text == "Привет\n\nЭто меню" and [b.text for b in buttons_of(menu)] == ["Дальше"]


async def test_a_long_text_does_not_go_under_a_film_in_an_ordinary_menu(app: App) -> None:
    app.services.ui.simple[OWNER_ID] = True
    short = await show(app)
    long = await show(app, Screen("main", "я" * 1025, HELLO.rows), edit=short)
    assert long.text and not app.env.chat(OWNER_ID).messages[:-1], "the short one is gone"
    again = await show(app, Screen("main", "ты" * 1000, HELLO.rows), edit=long)
    assert again.message_id == long.message_id, "a text is changed in place"
    assert (await show(app, edit=again)).animation
    assert len(app.env.chat(OWNER_ID).messages) == 1


async def test_an_ordinary_menu_with_the_same_film_changes_only_its_text(app: App) -> None:
    app.services.ui.simple[OWNER_ID] = True
    menu = await show(app)
    await show(app, Screen("main", "Другой текст", HELLO.rows), edit=menu)
    assert (app.env.calls.count(EditMessageCaption), app.env.calls.count(EditMessageMedia)) == (1, 0), "the film goes on"
    await show(app, Screen("help", "Помощь", HELLO.rows), edit=menu)
    assert app.env.calls.count(EditMessageMedia) == 1 and text_of(last_menu(app)) == "Помощь"


@pytest.mark.parametrize("simple", [False, True])
async def test_a_menu_of_the_older_version_is_replaced(app: App, simple: bool, tmp_path: Path) -> None:
    """It is a picture with a caption: Telegram cannot make a rich message out of it."""
    (tmp_path / "old.png").write_bytes(b"png")
    old = await app.env.bot(SendPhoto(chat_id=OWNER_ID, photo=FSInputFile(tmp_path / "old.png"), caption="старое меню"))
    app.services.ui.simple[OWNER_ID] = simple
    menu = await show(app, edit=old)
    assert [m.message_id for m in app.env.chat(OWNER_ID).messages] == [menu.message_id], "one menu on the screen"
    assert bool(menu.animation) is simple and bool(menu.rich_message) is not simple
    assert (menu.message_id == old.message_id) is simple, "the ordinary one takes the place of the picture"


async def test_an_old_menu_that_cannot_be_deleted_does_not_matter(app: App, tmp_path: Path) -> None:
    (tmp_path / "old.png").write_bytes(b"png")
    old = await app.env.bot(SendPhoto(chat_id=OWNER_ID, photo=FSInputFile(tmp_path / "old.png")))
    app.env.on(DeleteMessage).raises(TelegramBadRequest, "Bad Request: message can't be deleted for everyone")
    assert (await show(app, edit=old)).rich_message


async def test_a_menu_that_is_gone_or_too_old_comes_again(app: App) -> None:
    menu = await show(app)
    app.env.on(EditMessageText).raises(TelegramBadRequest, "Bad Request: message to edit not found")
    assert (await show(app, edit=menu)).message_id != menu.message_id


async def test_nothing_happens_when_the_screen_is_the_same(app: App) -> None:
    menu = await show(app)
    app.env.on(EditMessageText).raises(TelegramBadRequest, "Bad Request: message is not modified: specified new message content")
    assert (await show(app, edit=menu)).message_id == menu.message_id and len(app.env.chat(OWNER_ID).messages) == 1


async def test_a_reminder_with_a_button_stays(app: App) -> None:
    """Its button opens a menu, but the reminder itself is not one."""
    reminder = await app.env.bot(SendMessage(chat_id=OWNER_ID, text="Pro скоро закончится"))
    menu = await show(app, edit=reminder)
    assert [m.message_id for m in app.env.chat(OWNER_ID).messages] == [reminder.message_id, menu.message_id]


async def test_a_blocked_bot_is_not_an_error(app: App, caplog: pytest.LogCaptureFixture) -> None:
    app.env.on(SendRichMessage).raises(TelegramForbiddenError, "Forbidden: bot was blocked by the user")
    assert await app.services.ui.show(OWNER_ID, "ru", HELLO) is None
    assert not caplog.records


async def test_a_missing_film_does_not_take_the_menu_away(app: App, tmp_path: Path) -> None:
    app.services.banners.directory = tmp_path
    menu = await show(app)
    assert text_of(menu) == "Привет\nЭто меню" and buttons_of(menu)
    app.services.ui.simple[OWNER_ID] = True
    assert text_of(await show(app)) == "Привет\n\nЭто меню"
