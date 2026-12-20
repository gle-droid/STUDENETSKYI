"""The bot's own chat: /start shows a banner menu with coloured buttons; buttons edit it in place."""

from __future__ import annotations

from aiogram.methods import EditMessageCaption, EditMessageMedia, SendPhoto, SetMyCommands
from aiogram.types import Message

from app.i18n import t
from tests.conftest import App


def buttons(message: Message) -> list:
    assert message.reply_markup is not None
    return [b for row in message.reply_markup.inline_keyboard for b in row]


def button(message: Message, text_part: str):  # type: ignore[no-untyped-def]
    for item in buttons(message):
        if text_part in item.text:
            return item
    raise AssertionError(f"no button containing {text_part!r}: {[b.text for b in buttons(message)]}")


async def test_start_shows_banner_menu(app: App) -> None:
    await app.owner.send("/start")
    sent = app.env.calls.last(SendPhoto)
    assert "GHOSTBOX" in (sent.caption or "")
    menu = app.owner_dm().messages[-1]
    assert menu.photo, "the menu is a picture with a caption, like popular bots"
    texts = [b.text for b in buttons(menu)]
    for key in ("menu.functions", "menu.business", "menu.ai", "menu.settings", "menu.help", "menu.profile"):
        assert t("ru", key) in texts
    styles = {b.text: b.style for b in buttons(menu)}
    assert styles[t("ru", "menu.functions")] == "primary"
    assert styles[t("ru", "menu.business")] == "success"


async def test_navigation_edits_the_same_message(app: App) -> None:
    await app.owner.send("/start")
    menu = app.owner_dm().messages[-1]
    await app.owner.click(button(menu, "Функции"), message=menu)
    assert app.env.calls.count(EditMessageMedia) + app.env.calls.count(EditMessageCaption) >= 1
    functions = app.owner_dm().require_message(menu.message_id)
    assert t("ru", "cat.ai") in [b.text for b in buttons(functions)]

    await app.owner.click(button(functions, "ИИ и генерация"), message=functions)
    category = app.owner_dm().require_message(menu.message_id)
    await app.owner.click(button(category, "прожарка"), message=category)
    card = app.owner_dm().require_message(menu.message_id)
    assert ".roast" in (card.caption or card.text or "")
    back = button(card, "Назад")
    assert back.style == "danger"
    await app.owner.click(back, message=card)
    assert len([m for m in app.owner_dm().messages if m.from_user and m.from_user.is_bot]) == 1, "no new messages"


async def test_profile_and_help_screens(app: App) -> None:
    await app.owner.send("/menu")
    menu = app.owner_dm().messages[-1]
    await app.owner.click(button(menu, "профиль"), message=menu)
    profile = app.owner_dm().require_message(menu.message_id)
    assert str(1001) in (profile.caption or "")
    await app.owner.click(button(profile, "Назад"), message=profile)
    await app.owner.click(button(menu, "Помощь"), message=menu)
    help_screen = app.owner_dm().require_message(menu.message_id)
    await app.owner.click(button(help_screen, "команд"), message=help_screen)
    assert any(".spam" in (m.text or "") for m in app.owner_dm().messages), "full command list is sent as text"


async def test_dot_help_and_unknown_command_in_dm(app: App) -> None:
    await app.owner.send(".help")
    assert ".antichat" in (app.owner_dm().messages[-1].text or "")
    await app.owner.send(".nosuchcommand")
    assert "Неизвестная команда" in (app.owner_dm().messages[-1].text or "")
    await app.owner.send("привет")
    assert app.owner_dm().messages[-1].text == t("ru", "private.hint").replace("<code>", "").replace("</code>", "")


async def test_set_my_commands_not_called_by_handlers(app: App) -> None:
    await app.owner.send("/start")
    assert app.env.calls.count(SetMyCommands) == 0
