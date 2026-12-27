"""The bot's own animated emoji: the files, the set in Telegram, and the buttons they stand on."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.methods import CreateNewStickerSet, GetStickerSet, SendAnimation, SendMessage, SendRichMessage
from aiogram.types import (
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputSticker,
    Message,
    RichMessageButton,
    RichTextCustomEmoji,
    Sticker,
    StickerSet,
)

from app.i18n import LANGUAGES
from app.keyboards.common import btn
from app.ui.icons import FOLDER, IconStore, plain
from app.ui.screen import Screen
from tests.conftest import CONNECTION_ID, OWNER_ID, PARTNER_ID, App
from tests.screens import buttons_of
from tests.test_business import connect

IDS = {"👻": "101", "🔥": "102", "📖": "103"}
SCREEN = Screen("main", "<b>🔥 Прожарка</b>\n\nЭто меню", [[btn("📖 Помощь", "n:help", "primary"), btn("Без значка", "n:main")]])


def sticker(emoji: str) -> Sticker:
    size = {"width": 100, "height": 100, "is_animated": False, "is_video": True}
    return Sticker(file_id=emoji, file_unique_id=emoji, type="custom_emoji", emoji=emoji, custom_emoji_id=f"id-{emoji}", **size)


class Shop:
    """Telegram's side of `load`: it keeps one set of emoji."""

    def __init__(self, refuses: Callable[[str], Exception | None] = lambda emoji: None) -> None:
        self.emoji: list[str] | None = None
        self.title = ""
        self.refuses = refuses
        self.calls: Counter[str] = Counter()

    async def get_sticker_set(self, name: str) -> StickerSet:
        self.calls["get"] += 1
        if self.emoji is None:
            raise TelegramBadRequest(GetStickerSet(name=name), "Bad Request: STICKERSET_INVALID")
        return StickerSet(name=name, title=self.title, sticker_type="custom_emoji", stickers=[sticker(e) for e in self.emoji])

    async def create_new_sticker_set(self, user_id: int, name: str, title: str, stickers: list[InputSticker], sticker_type: str) -> bool:
        self.calls["create"] += 1
        assert self.emoji is None and user_id == OWNER_ID and sticker_type == "custom_emoji" and name.endswith("_by_ghostbox_test_bot")
        for item in stickers:
            self._take(item)
        self.title = title
        return True

    async def set_sticker_set_title(self, name: str, title: str) -> bool:
        self.calls["title"] += 1
        assert self.emoji is not None and len(title) <= 64 and name.endswith("_by_ghostbox_test_bot")
        self.title = title
        return True

    async def add_sticker_to_set(self, user_id: int, name: str, sticker: InputSticker) -> bool:
        self.calls["add"] += 1
        assert self.emoji is not None and user_id == OWNER_ID and name.endswith("_by_ghostbox_test_bot")
        self._take(sticker)
        return True

    def _take(self, item: InputSticker) -> None:
        assert item.format == "video" and isinstance(item.sticker, FSInputFile)
        if error := self.refuses(item.emoji_list[0]):
            raise error
        self.emoji = [*(self.emoji or []), plain(item.emoji_list[0])]  # Telegram may leave out the "draw it in colour" sign


async def load(icons: IconStore, shop: Shop) -> None:
    await icons.load(shop, OWNER_ID, "ghostbox_test_bot")  # type: ignore[arg-type]


def store() -> IconStore:
    return IconStore(pause=0)


# ---------------------------------------------------------------------- files
def test_every_emoji_has_a_file_that_telegram_takes() -> None:
    icons = json.loads((FOLDER / "icons.json").read_text())
    assert {path.stem for path in FOLDER.glob("*.webm")} == set(icons)
    assert len({plain(emoji) for emoji in icons.values()}) == len(icons) <= 200
    for path in FOLDER.glob("*.webm"):
        data = path.read_bytes()
        assert len(data) <= 64 * 1024 and b"V_VP9" in data, path.name


def test_the_buttons_of_every_menu_have_an_icon(app: App) -> None:
    known = store()
    known.use({plain(emoji): "x" for emoji in known.files})
    labels = [f"{feature.emoji} x" for feature in app.services.registry.features()]
    for table in LANGUAGES.values():
        for key, text in table.items():
            section, _, name = key.partition(".")
            if section in {"menu", "cat"} or (name.startswith("btn") and section != "ghost"):  # that one is under a notice
                labels += [text] if isinstance(text, str) and not text[0].isalnum() and text[0] != "{" else []
    assert [label for label in labels if known.split(label) is None] == []


# ---------------------------------------------------------------------- the set
async def test_the_set_is_made_once() -> None:
    shop, icons = Shop(), store()
    await load(icons, shop)
    assert shop.emoji is not None and len(shop.emoji) == len(icons.files)
    found = icons.split("⚙️ Настройки")
    assert found is not None and (found.id, found.emoji, found.rest) == ("id-⚙", "⚙️", "Настройки")
    after_restart = store()
    await load(after_restart, shop)
    assert after_restart.split("👻 Функции") and shop.calls["create"] == 1
    calls = shop.calls.total()
    await load(after_restart, shop)
    assert shop.calls.total() == calls, "it has everything"


async def test_one_bad_emoji_does_not_stop_the_others() -> None:
    bad = TelegramBadRequest(GetStickerSet(name="x"), "Bad Request: STICKER_EMOJI_INVALID")
    shop, icons = Shop(lambda emoji: bad if emoji == "👑" else None), store()
    await load(icons, shop)
    assert icons.split("👑 Pro") is None and icons.split("👻 Функции")
    shop.refuses = lambda emoji: None
    before = shop.calls["add"]
    await load(icons, shop)
    assert icons.split("👑 Pro") and shop.calls["add"] == before + 1, "the next time only what is missing is added"


async def test_the_set_says_which_bot_it_is_from() -> None:
    shop, icons = Shop(), store()
    await load(icons, shop)
    assert "@ghostbox_test_bot" in shop.title and not shop.calls["title"]
    shop.title = "GHOSTBOX"  # as the first sets were called
    after_restart = store()
    await load(after_restart, shop)
    assert "@ghostbox_test_bot" in shop.title and shop.calls["title"] == 1
    await load(store(), shop)
    assert shop.calls["title"] == 1, "only when it is another one"


async def test_the_main_menu_gives_the_emoji_when_all_of_them_are_there(app: App) -> None:
    async def links() -> list[str]:
        await app.owner.send("/menu")
        return [button.url for button in buttons_of(app.env.chat(OWNER_ID).messages[-1]) if button.url and "addemoji" in button.url]

    assert await links() == [], "there is nothing to give yet"
    await load(app.services.icons, Shop())
    assert await links() == ["https://t.me/addemoji/ghostbox2_by_ghostbox_test_bot"]


async def test_a_flood_limit_is_obeyed() -> None:
    """The bot stops, and goes on at one of the next hourly tries: nobody waits for the emoji."""
    flood = TelegramRetryAfter(GetStickerSet(name="x"), "Too Many Requests", retry_after=3000)
    shop, icons = Shop(lambda emoji: flood if emoji == "👑" else None), store()
    await load(icons, shop)
    assert shop.emoji is not None and len(shop.emoji) < len(icons.files)
    assert icons.split(f"{shop.emoji[0]} x"), "what is there is used"
    calls = shop.calls.total()
    await load(icons, shop)
    assert shop.calls.total() == calls, "not before Telegram allows"


async def test_without_a_set_the_menu_has_ordinary_emoji(app: App) -> None:
    app.env.on(GetStickerSet).raises(TelegramBadRequest, "Bad Request: STICKERSET_INVALID")
    app.env.on(CreateNewStickerSet).raises(TelegramBadRequest, "Bad Request: PEER_ID_INVALID")
    await app.services.icons.load(app.env.bot, OWNER_ID, "ghostbox_test_bot")
    menu = await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    assert menu is not None and buttons_of(menu)[0].text == "📖 Помощь"


# ---------------------------------------------------------------------- buttons
def sent_button(app: App) -> RichMessageButton:
    call = app.env.calls.last(SendRichMessage)
    return next(block.buttons[0] for block in call.rich_message.blocks if block.type == "buttons")


async def test_a_rich_menu_shows_our_emoji(app: App) -> None:
    app.services.icons.use(IDS)
    await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    button = sent_button(app)
    emoji, label = button.text
    assert isinstance(emoji, RichTextCustomEmoji) and (emoji.custom_emoji_id, emoji.alternative_text) == ("103", "📖")
    assert label == " Помощь" and (button.style, button.callback_data) == ("primary", "n:help")
    heading = next(block for block in app.env.calls.last(SendRichMessage).rich_message.blocks if block.type == "heading")
    assert heading.text[0].custom_emoji_id == "102" and heading.text[1] == " Прожарка"


async def test_an_ordinary_menu_shows_our_emoji(app: App) -> None:
    app.services.icons.use(IDS)
    app.services.ui.simple[OWNER_ID] = True
    await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    call = app.env.calls.last(SendAnimation)
    button, other = call.reply_markup.inline_keyboard[0]
    assert (button.text, button.icon_custom_emoji_id, button.style) == ("Помощь", "103", "primary")
    assert (other.text, other.icon_custom_emoji_id) == ("Без значка", None)
    assert call.caption.startswith('<b><tg-emoji emoji-id="102">🔥</tg-emoji> Прожарка</b>')


async def test_a_screen_keeps_its_own_buttons(app: App) -> None:
    app.services.icons.use(IDS)
    for _ in range(2):
        await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    assert isinstance(SCREEN.rows[0][0], InlineKeyboardButton) and SCREEN.rows[0][0].text == "📖 Помощь"


async def test_if_telegram_refuses_our_emoji_the_same_menu_has_ordinary_ones(app: App) -> None:
    app.services.icons.use(IDS)
    has_icons = app.env.on(SendRichMessage).where(
        lambda call: '"custom_emoji"' in call.rich_message.model_dump_json(exclude={"blocks": {0}})
    )
    has_icons.raises(TelegramBadRequest, "Bad Request: custom emoji are not allowed")  # the owner of the bot has no Premium
    menu = await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    assert menu is not None and menu.rich_message and buttons_of(menu)[0].text == "📖 Помощь"
    assert app.services.icons.split("👻 Функции") is None, "the next screens do not try for a while"


async def test_another_error_is_not_blamed_on_the_emoji(app: App) -> None:
    app.services.icons.use(IDS)
    app.env.on(SendRichMessage).raises(TelegramBadRequest, "Bad Request: RICH_MESSAGE_INVALID")
    menu = await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    assert menu is not None and menu.animation and app.services.icons.split("👻 Функции")


def without_icons(menu: Message) -> Message:
    """The same menu as Telegram returns it when the owner of the bot has no Premium: no error, and no emoji of ours."""
    if menu.rich_message:
        text = menu.model_dump_json()
        return Message.model_validate_json(re.sub(r'\{"type":"custom_emoji"[^}]*\}', '""', text))
    assert menu.reply_markup is not None
    rows = [[button.model_copy(update={"icon_custom_emoji_id": None}) for button in row] for row in menu.reply_markup.inline_keyboard]
    return menu.model_copy(update={"reply_markup": InlineKeyboardMarkup(inline_keyboard=rows)})


@pytest.mark.parametrize("simple", [False, True])
async def test_nobody_is_left_with_a_menu_without_any_emoji(app: App, simple: bool) -> None:
    app.services.icons.use(IDS)
    app.services.ui.simple[OWNER_ID] = simple
    menu = await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    assert menu is not None
    app.env.on(SendAnimation if simple else SendRichMessage).returns(without_icons(menu), times=1)
    await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    shown = app.env.chat(OWNER_ID).messages
    assert len(shown) == 1 and buttons_of(shown[0])[0].text == "📖 Помощь", "the menu is corrected in place at once"
    assert app.services.icons.split("👻 Функции") is None


async def test_a_rich_menu_with_the_ordinary_emoji_in_place_of_ours_is_good(app: App) -> None:
    app.services.icons.use(IDS)
    menu = await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    assert menu is not None
    text = re.sub(r'\{"type":"custom_emoji"[^}]*"alternative_text":("[^"]*")\}', r"\1", menu.model_dump_json())
    app.env.on(SendRichMessage).returns(Message.model_validate_json(text))
    await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    assert app.services.icons.split("👻 Функции")


# ---------------------------------------------------------------------- texts
def ours(emoji: str) -> str:
    return f'<tg-emoji emoji-id="{IDS[emoji]}">{emoji}</tg-emoji>'


def test_every_emoji_of_the_texts_has_an_icon(app: App) -> None:
    known = store()
    known.use({plain(emoji): "x" for emoji in known.files})
    line = re.compile(r"^(?:<[^>]+>)*([\U0001F000-\U0001FAFF\u2300-\u27BF\u2B00-\u2BFF]\ufe0f?) ", re.M)
    texts = [text for table in LANGUAGES.values() for text in table.values() if isinstance(text, str)]
    assert {emoji for text in texts for emoji in line.findall(text) if known.split(f"{emoji} x") is None} == set()


def test_our_emoji_stand_at_the_beginning_of_lines() -> None:
    icons = store()
    icons.use(IDS)
    assert icons.text("<b>🔥 Да</b>\n👻 раз 👻 два\n• 📖 три") == f"<b>{ours('🔥')} Да</b>\n{ours('👻')} раз 👻 два\n• {ours('📖')} три"
    again = icons.text("🔥 Да")
    assert icons.text(again) == again


@pytest.mark.parametrize(
    "text",
    [
        "<blockquote>🔥 а\n🔥 б</blockquote>",
        "Было:\n«да\n🔥 нет»",
        "<pre>🔥 а\n🔥 б</pre>",
        "<code>🔥 а</code>",
        "👻\u200d🔥 семья",
        "Саша 🔥",
    ],
)
def test_the_words_of_people_stay_as_they_are(text: str) -> None:
    icons = store()
    icons.use(IDS)
    assert icons.text(text) == text


async def test_an_answer_of_the_bot_has_our_emoji_after_a_menu_with_them_was_taken(app: App) -> None:
    await connect(app)
    app.services.icons.use(IDS)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[btn("📖 Помощь", "n:help")]])

    async def answer(**kwargs: object) -> SendMessage:
        chat = PARTNER_ID if kwargs.get("business_connection_id") else OWNER_ID
        await app.env.bot.send_message(chat, "🔥 Готово", reply_markup=keyboard, **kwargs)  # type: ignore[arg-type]
        return app.env.calls.last(SendMessage)

    assert (await answer()).text == "🔥 Готово", "nobody knows yet whether Telegram takes them"
    await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    sent = await answer()
    assert sent.text == f"{ours('🔥')} Готово"
    button = sent.reply_markup.inline_keyboard[0][0]
    assert (button.text, button.icon_custom_emoji_id) == ("Помощь", "103")
    assert (await answer(parse_mode=None)).text == "🔥 Готово"
    assert (await answer(business_connection_id=CONNECTION_ID)).text == "🔥 Готово", "what is said for the owner stays as written"
    app.services.icons.refused()
    assert (await answer()).text == "🔥 Готово"


async def test_a_refused_answer_is_sent_with_the_ordinary_emoji(app: App) -> None:
    app.services.icons.use(IDS)
    await app.services.ui.show(OWNER_ID, "ru", SCREEN)
    app.env.on(SendMessage).where(lambda call: "tg-emoji" in call.text).raises(TelegramBadRequest, "Bad Request: DOCUMENT_INVALID")
    await app.env.bot.send_message(OWNER_ID, "🔥 Готово")
    assert app.env.calls.last(SendMessage).text == "🔥 Готово"
    assert app.services.icons.split("👻 Функции") is None
