"""The bot's own chat: /start shows a menu with a film and buttons; the buttons change it in place."""

from __future__ import annotations

import pytest
from aiogram.methods import SetMyCommands
from aiogram.types import Message, RichBlockAnimation, RichBlockButtons, RichBlockDetails

from app.commands.registry import CATEGORY_ORDER, Category
from app.i18n import count, t
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.crawler import callback_buttons, press
from tests.screens import button, button_for, buttons_of, last_menu, menu_text, text_of
from tests.test_business import connect, dm_texts, owner_user_id


async def tap(app: App, *labels: str) -> Message:
    """Press the buttons with these texts one after another."""
    for label in labels:
        menu = last_menu(app)
        await app.owner.click(button(menu, label), message=menu)
    return last_menu(app)


def rows_of(message: Message) -> list[list[str | None]]:
    assert message.rich_message is not None
    return [[b.callback_data for b in block.buttons] for block in message.rich_message.blocks if isinstance(block, RichBlockButtons)]


async def test_the_menu_first_offers_to_connect(app: App) -> None:
    await app.owner.send("/start")
    menu = last_menu(app)
    assert menu.rich_message is not None and isinstance(menu.rich_message.blocks[0], RichBlockAnimation), "the film is on top"
    assert "Подключи бота к своему Telegram" in text_of(menu)
    assert t("ru", "pro.trial_waits", days=count("ru", "day", app.config.pro_trial_days)) in text_of(menu)
    assert rows_of(menu) == [
        ["n:business"],
        ["n:functions"],
        ["n:pro", "n:ai"],
        ["n:settings", "n:profile"],
        ["n:ref", "n:donate"],
        ["n:help"],
    ]
    assert button_for(menu, "n:business").style == "success" and button_for(menu, "n:functions").style == "primary"


async def test_the_menu_of_a_connected_person_shows_the_state(app: App) -> None:
    await connect(app)
    await app.owner.send("/menu")
    menu = last_menu(app)
    lines = text_of(menu).split("\n")
    assert lines[0] == "Бот подключён"
    assert rows_of(menu)[-2:] == [["n:ref", "n:donate"], ["n:help", "n:business"]]
    assert lines[-2].startswith("Pro: до ") and lines[-1].startswith("ИИ сегодня: 0")
    assert rows_of(menu)[:2] == [["s:catch:"], ["n:functions"]] and "n:business" in callback_buttons(menu)
    await app.services.settings.set(await owner_user_id(app), "pro.until", 1)
    await app.owner.send("/menu")
    assert "Pro: не активен" in menu_text(app) and button_for(last_menu(app), "n:pro").style == "success"


async def test_navigation_changes_the_same_message(app: App) -> None:
    await app.owner.send("/start")
    sent = len(app.owner_dm().messages)
    first = last_menu(app).message_id
    functions = await tap(app, "Функции")
    assert "Рифма" in text_of(functions) and [len(row) for row in rows_of(functions)] == [1, 2, 2, 2, 2, 1]
    category = await tap(app, "ИИ")
    assert ".roast" in text_of(category)
    card = await tap(app, "Прожарка")
    assert text_of(card).startswith("🔥 Прожарка") and t("ru", "card.where") in text_of(card)
    assert button(card, "Назад").style == "danger"
    assert ".roast" in text_of(await tap(app, "Назад")), "back to the category"
    assert callback_buttons(await tap(app, "Все разделы")) == callback_buttons(functions)
    assert text_of(await tap(app, "Назад")).startswith("Подключи бота")
    assert last_menu(app).message_id == first and len(app.owner_dm().messages) == sent, "no new messages"


async def test_ai_opens_from_the_main_menu_and_from_the_functions(app: App) -> None:
    await app.owner.send("/menu")
    ai = await tap(app, "ИИ")
    assert button(ai, "Назад").callback_data == "n:main" and "c:voice" not in callback_buttons(ai)
    assert button_for(ai, "n:ai_settings") and "не подключён" in text_of(ai)
    assert button(await tap(app, "Настройки ИИ"), "Назад").callback_data == "n:ai"
    await tap(app, "Назад", "Назад", "Функции", "ИИ")
    assert button(last_menu(app), "Все разделы").callback_data == "n:functions"


async def test_the_sections_are_leafed_through_in_a_circle(app: App) -> None:
    await app.owner.send("/menu")
    first = last_menu(app).message_id
    section = await tap(app, "Функции", "ИИ")
    names = [category.value for category in CATEGORY_ORDER]
    assert len(names) == 9
    seen = []
    for number, _ in enumerate(names, 1):
        pager = rows_of(section)[-2]
        assert [button_for(section, data).text for data in pager] == ["‹ Назад", f"{number} / 9", "Вперёд ›"]
        seen.append(pager[1])
        section = await tap(app, "Вперёд")
    assert seen == [f"c:{name}" for name in names]
    assert rows_of(section)[-2][1] == "c:ai", "after the last one comes the first"
    assert rows_of(await tap(app, "‹ Назад"))[-2][1] == f"c:{names[-1]}"
    assert last_menu(app).message_id == first


async def test_every_function_is_in_a_section(app: App) -> None:
    registry = app.services.registry
    assert all(registry.features(category) for category in CATEGORY_ORDER) and set(CATEGORY_ORDER) == set(Category)
    assert sum(len(registry.features(category)) for category in CATEGORY_ORDER) == len(registry.features())
    assert [feature.key for feature in registry.features(Category.FONTS)] == ["font", "flip", "zalgo", "morze", "type"]
    tools = {feature.key: feature.commands for feature in registry.features(Category.TOOLS)}
    assert tools["mute"] == ("mute", "unmute") and tools["warn"] == ("warn", "unwarn")
    assert [feature.key for feature in registry.features(Category.VOICE)] == ["say", "mic", "sound"]
    assert [feature.key for feature in registry.features(Category.SECRET)] == ["ghost", "stalk", "burn"]


async def test_what_uses_ai_is_in_the_ai_section(app: App) -> None:
    """Every answer of these functions costs a request; the pictures of `.meme` do not."""
    await app.owner.send("/menu")
    await press(app, OWNER_ID, last_menu(app), "c:ai")
    assert set(callback_buttons(last_menu(app))) >= {"f:rhyme:show", "f:role:show", "f:roast:show", "f:sokrat:show"}
    assert "f:meme:show" not in callback_buttons(last_menu(app))
    await press(app, OWNER_ID, last_menu(app), "c:humor")
    assert "f:meme:show" in callback_buttons(last_menu(app))


async def test_a_card_has_the_details_inside_and_a_switch(app: App) -> None:
    await app.owner.send("/menu")
    await press(app, OWNER_ID, last_menu(app), "f:mute:show")
    card = last_menu(app)
    assert card.rich_message is not None
    (details,) = [block for block in card.rich_message.blocks if isinstance(block, RichBlockDetails)]
    assert details.summary == t("ru", "card.btn_details") and not details.is_open
    assert t("ru", "card.how") in text_of(card) and "f:mute:details" not in callback_buttons(card), "it unfolds without the bot"
    await press(app, OWNER_ID, card, "f:mute:off")
    assert t("ru", "card.state_off") in text_of(last_menu(app))
    assert button_for(last_menu(app), "f:mute:on").style == "success"
    await press(app, OWNER_ID, card, "c:tools")
    assert button_for(last_menu(app), "f:mute:show").text.endswith("❌")


async def test_the_options_change_in_place(app: App) -> None:
    await app.owner.send("/settings")
    options = await tap(app, "Параметры")
    title = text_of(options).split("\n")[0]
    for data in ("s:spam_int:", "s:print_min:", "s:bull:", "s:profanity:", "s:delcmd:"):
        before = button_for(last_menu(app), data).text
        await press(app, OWNER_ID, last_menu(app), data)
        assert button_for(last_menu(app), data).text != before
        assert menu_text(app).startswith(title), "still the same screen"
    assert button(last_menu(app), "Назад").callback_data == "n:settings"


async def test_everything_is_switched_off_in_the_list_of_chats(app: App) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    await app.owner_in_business_chat().send(".echo")
    assert await app.services.echo.is_enabled(await owner_user_id(app), PARTNER_ID)
    await app.owner.send("/settings")
    await tap(app, "Чаты", t("ru", "features.btn_modes_off"))
    assert not await app.services.echo.is_enabled(await owner_user_id(app), PARTNER_ID)
    assert "s:modes_off:" in callback_buttons(last_menu(app)), "the list of chats stays open"


async def test_profile_and_help(app: App) -> None:
    await app.owner.send("/menu")
    profile = text_of(await tap(app, "Профиль"))
    assert str(OWNER_ID) in profile and "Олег" in profile
    sent = len(app.owner_dm().messages)
    commands = await tap(app, "Назад", "Помощь", "команды")
    assert all(f".{name} — " in text_of(commands) for name in ("spam", "rhyme", "roll", "antidelete"))
    assert ".unspam —" not in text_of(commands), "how to stop is said once, at the end"
    assert len(app.owner_dm().messages) == sent, "the list opens in the menu itself"


async def test_dot_help_and_unknown_command_in_dm(app: App) -> None:
    await app.owner.send(".help")
    assert ".antichat" in dm_texts(app)[-1]
    await app.owner.send(".nosuchcommand")
    assert "Неизвестная команда" in dm_texts(app)[-1]
    await app.owner.send("привет")
    assert dm_texts(app)[-1] == t("ru", "private.hint").replace("<code>", "").replace("</code>", "")


async def test_set_my_commands_not_called_by_handlers(app: App) -> None:
    await app.owner.send("/start")
    assert app.env.calls.count(SetMyCommands) == 0


# ---------------------------------------------------------------------- /simple
async def test_simple_brings_the_ordinary_menu_and_back(app: App) -> None:
    await app.owner.send("/menu")
    rich = buttons_of(last_menu(app))
    await app.owner.send("/simple")
    menu = last_menu(app)
    assert menu.animation and menu.reply_markup is not None and not menu.rich_message
    assert [(b.text, b.callback_data, b.style) for b in buttons_of(menu)] == [(b.text, b.callback_data, b.style) for b in rich]
    await tap(app, "Функции")
    assert last_menu(app).animation and last_menu(app).message_id == menu.message_id and "Рифма" in menu_text(app)
    await app.restart()
    await app.owner.send("/menu")
    assert last_menu(app).animation, "the choice is remembered"
    await app.owner.send("/simple")
    assert last_menu(app).rich_message


async def test_the_details_of_a_card_open_with_a_button_in_the_ordinary_menu(app: App) -> None:
    await app.owner.send("/simple")
    await press(app, OWNER_ID, last_menu(app), "f:mute:show")
    assert t("ru", "card.how") not in menu_text(app)
    await tap(app, t("ru", "card.btn_details"))
    assert t("ru", "card.how") in menu_text(app) and last_menu(app).animation
    await tap(app, t("ru", "card.btn_short"))
    assert t("ru", "card.how") not in menu_text(app)


async def test_the_way_out_of_an_empty_menu_is_told_once(app: App) -> None:
    """An old app shows the menu as "not supported", and the bot cannot see that."""
    await app.owner.send("/start")
    assert dm_texts(app)[-1] == t("ru", "simple.hint")
    await app.owner.send("/menu")
    await app.restart()
    await app.owner.send("/menu")
    assert dm_texts(app).count(t("ru", "simple.hint")) == 1


@pytest.mark.parametrize("how", ["simple", "a button"])
async def test_no_hint_without_a_new_rich_menu(app: App, how: str) -> None:
    user, _ = await app.services.users.register(app.owner.user.as_user())
    await app.services.settings.set(user.id, "ui.simple_offered", how == "a button")
    if how == "a button":
        await app.owner.send("/menu")
        await app.services.settings.set(user.id, "ui.simple_offered", False)
        await tap(app, "Функции")
    else:
        await app.owner.send("/simple")
        await app.owner.send("/menu")
    assert t("ru", "simple.hint") not in dm_texts(app)


async def test_the_guide_does_not_ask_for_premium(app: App) -> None:
    """Bot API, May 2026: business bots work for accounts without Telegram Premium."""
    await app.owner.send("/start")
    guide = text_of(await tap(app, "Подключ"))
    assert "Premium не нужен" in guide and "Нужен Telegram Premium" not in guide
