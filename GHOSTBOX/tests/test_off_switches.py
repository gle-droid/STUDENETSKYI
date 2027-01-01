"""Whatever is on can always be switched off: without Pro, in a forbidden chat, with the feature disabled."""

from __future__ import annotations

import asyncio

import pytest
from aiogram.methods import SendMessage

from app.commands.registry import ChatKind
from app.services.chat_modes import (
    ANTIGIF,
    ANTIMAT,
    BAN,
    ECHO,
    GHOST,
    MEME,
    MIC,
    NODELETE,
    PIKMI,
    RHYME,
    ROAST,
    ROLE,
    SAY,
    SOKRAT,
    STALK,
    TWIN,
    VANISH,
    WARN,
)
from tests.conftest import GROUP_ID, OWNER_ID, PARTNER_ID, App
from tests.crawler import press
from tests.screens import last_menu, menu_text
from tests.test_business import connect, dm_texts, modes_on, owner_user_id

OFF_COMMANDS = {
    "unecho": ECHO,
    "unroast": ROAST,
    "unmeme": MEME,
    "unrhyme": RHYME,
    "unroll": ROLE,
    "untwin": TWIN,
    "unsokrat": SOKRAT,
    "unbull": "bull",
    "unghost": GHOST,
    "unstalk": STALK,
    "unantimat": ANTIMAT,
    "unantigif": ANTIGIF,
    "unnodelete": NODELETE,
    "unpikmi": PIKMI,
    "unsay": SAY,
    "unmic": MIC,
    "unmute": "mute",
    "unwarn": WARN,
}


async def start_spam(app: App) -> int:
    await app.owner_in_business_chat().send('.spam "эй" 100 0.1')
    await asyncio.sleep(0.05)
    user_id = await owner_user_id(app)
    assert app.services.tasks.find(user_id, PARTNER_ID, "spam")
    return user_id


async def end_pro(app: App, user_id: int) -> None:
    await app.services.settings.set(user_id, "pro.until", 1)
    app.services.business.owner_ok_until.clear()


@pytest.mark.parametrize("obstacle", ["mute", "ban", "pro is over", "chat not allowed", "feature disabled"])
async def test_partner_stop_word_always_stops_spam(app: App, obstacle: str) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await start_spam(app)
    if obstacle == "mute":
        await app.owner_in_business_chat().send(".mute")
    elif obstacle == "ban":
        await app.owner_in_business_chat().send(".ban стоп")
    elif obstacle == "pro is over":
        await end_pro(app, user_id)
    elif obstacle == "chat not allowed":
        await app.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    else:
        await app.services.settings.set(user_id, "commands.disabled", ["spam"])
    if app.services.tasks.find(user_id, PARTNER_ID, "spam"):
        await app.partner_in_business_chat().send("Стоп!")
        assert any("попросил остановиться" in text or "стоп" in text.lower() for text in dm_texts(app)[-2:]), dm_texts(app)[-2:]
    assert not app.services.tasks.find(user_id, PARTNER_ID, "spam")
    count = app.env.calls.count(SendMessage)
    await asyncio.sleep(0.25)
    assert app.env.calls.count(SendMessage) == count, "nothing more is sent to the partner"


async def test_stop_word_touches_only_spam(app: App) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await start_spam(app)
    await app.owner_in_business_chat().send(".mute")
    await app.owner_in_business_chat().send(".echo")
    await app.partner_in_business_chat().send("стоп")
    assert not app.services.tasks.find(user_id, PARTNER_ID, "spam")
    assert await app.services.modes.is_enabled(user_id, PARTNER_ID, "mute")
    assert await app.services.modes.is_enabled(user_id, PARTNER_ID, ECHO)


async def test_owner_saying_stop_changes_nothing(app: App) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await start_spam(app)
    await app.owner_in_business_chat().send("стоп")
    assert app.services.tasks.find(user_id, PARTNER_ID, "spam")


@pytest.mark.parametrize("obstacle", ["pro is over", "chat not allowed", "feature disabled"])
async def test_modes_can_always_be_switched_off(app: App, obstacle: str) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await owner_user_id(app)
    for feature in {*OFF_COMMANDS.values(), BAN}:
        await app.services.modes.set(user_id, PARTNER_ID, feature, True, {"words": ["раз"]} if feature == BAN else {})
    if obstacle == "pro is over":
        await end_pro(app, user_id)
    elif obstacle == "chat not allowed":
        await app.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    else:
        features = [f.key for f in app.services.registry.features()]
        await app.services.settings.set(user_id, "commands.disabled", features)
    for command, feature in OFF_COMMANDS.items():
        await app.owner_in_business_chat().send(f".{command}")
        assert not await app.services.modes.is_enabled(user_id, PARTNER_ID, feature), f".{command} did not work: {dm_texts(app)[-1]}"
    await app.owner_in_business_chat().send(".unban все")
    assert not await app.services.modes.is_enabled(user_id, PARTNER_ID, BAN), dm_texts(app)[-1]


@pytest.mark.parametrize("command", [".unspam", ".stop"])
@pytest.mark.parametrize("obstacle", ["pro is over", "chat not allowed"])
async def test_spam_can_always_be_stopped_by_the_owner(app: App, command: str, obstacle: str) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await start_spam(app)
    if obstacle == "pro is over":
        await end_pro(app, user_id)
    else:
        # The chat gets forbidden by hand in the database: the menu button itself also stops the task.
        await app.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    if app.services.tasks.find(user_id):
        await app.owner_in_business_chat().send(command)
    assert not app.services.tasks.find(user_id)


async def test_commands_that_turn_things_on_still_need_pro_and_an_allowed_chat(app: App) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await owner_user_id(app)
    await app.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    await app.owner_in_business_chat().send(".echo")
    assert not await app.services.modes.is_enabled(user_id, PARTNER_ID, ECHO)
    await app.services.business.set_chat_allowed(user_id, PARTNER_ID, True)
    await end_pro(app, user_id)
    for spec in app.services.registry.commands(include_hidden=True):
        if spec.toggleable and ChatKind.BUSINESS in spec.contexts:
            await app.owner_in_business_chat().send(f".{spec.name}")
            assert "Pro" in dm_texts(app)[-1], f".{spec.name}: {dm_texts(app)[-1]}"
    assert not await modes_on(app)


async def test_disabled_feature_stops_working_and_comes_back(app: App) -> None:
    """The switch in Settings → Functions is a master switch: off = nothing of the feature runs, on = as before."""
    await connect(app)
    chat, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    await partner.send("привет")
    user_id = await owner_user_id(app)
    await chat.send(".echo")
    await chat.send(".mute")
    await app.services.settings.set(user_id, "commands.disabled", ["echo", "mute"])
    await partner.send("не повторяй")
    texts = [m.text for m in partner.chat.messages]
    assert texts.count("не повторяй") == 1, "echo is off; the message is not deleted: mute is off"
    await app.services.settings.set(user_id, "commands.disabled", ["mute"])
    await partner.send("повтори")
    assert [m.text for m in partner.chat.messages].count("повтори") == 2
    await app.services.settings.set(user_id, "commands.disabled", [])
    await partner.send("тишина")
    assert "тишина" not in [m.text for m in partner.chat.messages], "mute works again"


async def test_switching_a_feature_off_stops_its_running_task(app: App) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await start_spam(app)
    await app.owner_in_business_chat().send(".print 5")
    await app.owner.send("/settings")
    menu = app.owner_dm().messages[-1]
    await press(app, OWNER_ID, menu, "s:feat:spam")
    assert not app.services.tasks.find(user_id, task_type="spam")
    assert app.services.tasks.find(user_id, task_type="print")
    await press(app, OWNER_ID, menu, "f:print:off")
    assert not app.services.tasks.find(user_id)


@pytest.mark.parametrize("how", ["block", "whitelist"])
async def test_forbidding_a_chat_stops_tasks_in_it(app: App, how: str) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await start_spam(app)
    await app.owner_in_business_chat().send(".print 5")
    await app.owner.send("/menu")
    menu = app.owner_dm().messages[-1]
    await press(app, OWNER_ID, menu, f"ch:block:{PARTNER_ID}:0" if how == "block" else "ch:mode_wl:0:0")
    assert not app.services.tasks.find(user_id), "nothing keeps running in a chat the owner forbade"


async def test_turning_everything_off_counts_only_what_was_on(app: App) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await owner_user_id(app)
    for mode in (ECHO, "mute", GHOST):
        await app.services.modes.set(user_id, PARTNER_ID, mode, True, {})
    await app.services.modes.set(user_id, PARTNER_ID, GHOST, False, {})
    await app.services.modes.set(user_id, 777, ECHO, True, {})
    assert await app.services.switch.modes_off(user_id, PARTNER_ID) == 2
    assert await app.services.modes.is_enabled(user_id, 777, ECHO), "another chat is not touched"
    assert await app.services.switch.modes_off(user_id) == 1
    assert await app.services.switch.modes_off(user_id) == 0
    assert not await modes_on(app)


async def test_nothing_acts_in_a_forbidden_chat(app: App) -> None:
    """Neither the filters nor the notices about deleted messages: a forbidden chat is left alone."""
    await connect(app)
    partner = app.partner_in_business_chat()
    user_id = await owner_user_id(app)
    await app.services.settings.set(user_id, "antidelete.enabled", True)
    await partner.send("удалю потом")
    kept = partner.chat.messages[-1]
    for mode, config in ((ECHO, {}), ("mute", {}), (ANTIMAT, {}), (BAN, {"words": ["раз"]}), (GHOST, {})):
        await app.services.modes.set(user_id, PARTNER_ID, mode, True, config)
    await app.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    dm = len(app.owner_dm().messages)
    await partner.send("раз блять")
    await app.owner_in_business_chat().delete_business_messages([kept.message_id])
    await asyncio.sleep(0.2)
    assert [m.text for m in partner.chat.messages] == ["раз блять"], "not deleted, not repeated"
    assert len(app.owner_dm().messages) == dm, dm_texts(app)[dm:]


async def test_chat_menu_shows_what_is_on_and_turns_it_off(app: App) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await owner_user_id(app)
    await app.owner_in_business_chat().send(".mute 1h")
    await app.owner_in_business_chat().send(".ghost 5m")
    await app.services.settings.set(user_id, "commands.disabled", ["mute"])
    await app.owner.send("/menu")
    menu = last_menu(app)
    await press(app, OWNER_ID, menu, f"ch:open:{PARTNER_ID}:0")
    text = menu_text(app)
    assert "Мут: на паузе" in text and "Исчезающие сообщения" in text and "Эхо" not in text, text
    await press(app, OWNER_ID, menu, f"ch:modes_off:{PARTNER_ID}:0")
    assert "ничего" in menu_text(app)
    assert not await modes_on(app)


@pytest.mark.parametrize("obstacle", ["pro is over", "chat not allowed", "feature disabled"])
async def test_chat_menu_does_not_start_what_the_command_would_refuse(app: App, obstacle: str) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await owner_user_id(app)
    await app.owner.send("/menu")
    menu = last_menu(app)
    if obstacle == "pro is over":
        await end_pro(app, user_id)
    elif obstacle == "chat not allowed":
        await app.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    else:
        await app.services.settings.set(user_id, "commands.disabled", ["echo", "print"])
    answers = await press(app, OWNER_ID, menu, f"ch:echo:{PARTNER_ID}:0")
    assert answers[0].show_alert and not await app.services.modes.is_enabled(user_id, PARTNER_ID, ECHO)
    answers = await press(app, OWNER_ID, menu, f"pr:{PARTNER_ID}:0:5")
    assert answers[0].show_alert and not app.services.tasks.find(user_id)
    await app.services.modes.set(user_id, PARTNER_ID, ECHO, True, {})
    await press(app, OWNER_ID, menu, f"ch:echo:{PARTNER_ID}:0")
    assert not await app.services.modes.is_enabled(user_id, PARTNER_ID, ECHO), "switching off always works"


async def test_notices_show_the_name_of_the_chat_as_it_is(app: App) -> None:
    await connect(app)
    name = "<Ко> & <b>я</b> &lt;"
    app.env.world.users[PARTNER_ID].first_name, app.env.world.users[PARTNER_ID].last_name = name, None
    app.env.world.chats[PARTNER_ID].first_name, app.env.world.chats[PARTNER_ID].last_name = name, None
    await app.partner_in_business_chat().send("привет")
    await app.owner.send("/menu")
    menu = app.owner_dm().messages[-1]
    for _ in range(2):  # switched on and off again
        answers = await press(app, OWNER_ID, menu, f"ch:echo:{PARTNER_ID}:0")
        assert name in (answers[0].text or "")
    await app.services.business.set_chat_allowed(await owner_user_id(app), PARTNER_ID, False)
    answers = await press(app, OWNER_ID, menu, f"pr:{PARTNER_ID}:0:5")
    assert name in (answers[0].text or "")


async def test_privacy_screen_shows_the_real_state_of_antidelete(app: App) -> None:
    await connect(app)
    user_id = await owner_user_id(app)
    await app.services.settings.set(user_id, "antidelete.enabled", True)
    await app.services.switch.set(user_id, "antidelete", False)
    assert not (await app.services.settings.prefs(user_id)).antidelete_on
    await app.owner.send("/menu")
    menu = app.owner_dm().messages[-1]
    await press(app, OWNER_ID, menu, "n:privacy")
    await press(app, OWNER_ID, menu, "s:antidelete:")
    assert (await app.services.settings.prefs(user_id)).antidelete_on, "one press is enough to turn it on"
    await press(app, OWNER_ID, menu, "s:antidelete:")
    assert not (await app.services.settings.prefs(user_id)).antidelete_on


async def test_vanishing_messages_stay_when_the_feature_is_switched_off(app: App) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await owner_user_id(app)
    chat = app.owner_in_business_chat()
    await chat.send(".ghost 1m")
    await chat.send("секрет")
    _, config = await app.services.modes.get(user_id, PARTNER_ID, VANISH)
    due = [[i[0], 0, i[2]] for i in config["pending"]]
    assert due
    await app.services.modes.update_config(user_id, PARTNER_ID, VANISH, pending=due)
    await app.services.switch.set(user_id, "ghost", False)
    assert await app.services.ghost.process_vanish() == 0
    assert "секрет" in [m.text for m in chat.chat.messages]
    _, config = await app.services.modes.get(user_id, PARTNER_ID, VANISH)
    assert config["pending"] == [], "and are not deleted later, as after .unghost"


async def test_one_damaged_chat_does_not_stop_vanishing_in_the_others(app: App) -> None:
    await connect(app)
    await app.partner_in_business_chat().send("привет")
    user_id = await owner_user_id(app)
    chat = app.owner_in_business_chat()
    await app.services.modes.set(user_id, 5, VANISH, True, {"delay": "x", "pending": [None, [1], "abc", ["1", 2, 3], {"a": 1}]})
    await app.services.modes.set(user_id, 6, VANISH, True, {"delay": 60, "pending": 7})
    await chat.send(".ghost 1m")
    await chat.send("секрет")
    _, config = await app.services.modes.get(user_id, PARTNER_ID, VANISH)
    await app.services.modes.update_config(user_id, PARTNER_ID, VANISH, pending=[[i[0], 0, i[2]] for i in config["pending"]])
    assert await app.services.ghost.process_vanish() == 1
    assert "секрет" not in [m.text for m in chat.chat.messages]


async def test_chat_title_and_ban_are_seen_at_once(app: App) -> None:
    """Chats are remembered in memory so that not every message writes to the database; changes still count immediately."""
    await connect(app)
    partner = app.partner_in_business_chat()
    user_id = await owner_user_id(app)
    await partner.send("раз")
    partner.chat.first_name = "Маша"
    await partner.send("два")
    chat = await app.services.business.get_chat(user_id, PARTNER_ID)
    assert chat is not None and chat.chat_title == "Маша"
    await app.owner_in_business_chat().send(".echo")
    await app.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    await partner.send("три")
    assert [m.text for m in partner.chat.messages].count("три") == 1


async def test_unknown_feature_cannot_be_switched(app: App) -> None:
    await app.owner.send("/menu")
    user_id = await owner_user_id(app)
    menu = app.owner_dm().messages[-1]
    for data in ("s:feat:нет", "s:feat:", "s:feat:help", "f:help:off", "f:stop:off"):
        await press(app, OWNER_ID, menu, data)
    assert (await app.services.settings.prefs(user_id)).get("commands.disabled") == []


async def test_group_member_list_ignores_dots(app: App) -> None:
    """«...» in a group is not a command, so nobody gets an account in the bot because of it."""
    await app.env.user(3003).in_(GROUP_ID).send("...")
    assert await app.services.users.get_by_telegram_id(3003) is None
