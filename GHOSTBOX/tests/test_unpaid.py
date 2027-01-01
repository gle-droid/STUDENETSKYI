"""The trial or Pro is over: nothing works for free, whatever was switched on before and whichever way it is tried."""

from __future__ import annotations

import asyncio
import time

import pytest
from aiogram.methods import DeleteBusinessMessages
from cryptography.fernet import Fernet

from app.commands.registry import ChatKind
from app.keyboards.callbacks import ArcCb, ChatCb, GhostCb
from app.services.growth_service import WRONG_CODES
from tests.conftest import GROUP_ID, OWNER_ID, PARTNER_ID, App
from tests.crawler import callback_buttons, crawl, press
from tests.screens import last_menu
from tests.test_ai import FakeFactory
from tests.test_business import connect, dm_texts, owner_user_id

OVER = "Пробный период закончился"
MODES = {
    "echo": {}, "sokrat": {}, "roast": {}, "rhyme": {}, "meme": {}, "bull": {}, "role": {"role": "бабка"}, "twin": {}, "ghost": {},
    "mute": {}, "antimat": {}, "antigif": {}, "nodelete": {}, "pikmi": {}, "ban": {"words": ["привет"]}, "say": {}, "mic": {},
    "warn": {"count": 1},
}  # fmt: skip


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"ai_provider": "anthropic", "ai_api_key": "sk-shared-test-key-0123456789", "ai_model": "claude-opus-5-5"}


@pytest.fixture
async def connected(app: App) -> App:
    await connect(app)
    app.services.ai.factory = FakeFactory()
    return app


async def pro_is_over(app: App) -> int:
    user_id = await owner_user_id(app)
    await app.services.settings.set_many(user_id, {"pro.trial_used": True, "pro.until": int(time.time()) - 1})
    return user_id


async def everything_on(app: App, chat_id: int) -> None:
    user_id = await owner_user_id(app)
    for feature, config in MODES.items():
        await app.services.modes.set(user_id, chat_id, feature, True, config)
    await app.services.settings.set(user_id, "auto", {"on": True, "rules": [["привет", "1500"]]})
    await app.services.settings.set(user_id, "afk", {"since": 0, "until": 0, "reason": "", "chats": {}})


async def test_nothing_that_was_on_goes_on_in_a_chat(connected: App) -> None:
    app = connected
    await everything_on(app, PARTNER_ID)
    await pro_is_over(app)
    app.services.business.owner_ok_until.clear()
    before = len(app.env.calls)
    await app.partner_in_business_chat().send("привет, сука")
    await app.owner_in_business_chat().send("моё сообщение")
    await asyncio.sleep(0.3)
    calls = [call for call in list(app.env.calls)[before:] if type(call).__name__ != "GetChatMember"]
    assert [getattr(call, "text", type(call).__name__) for call in calls] == [
        "👋 Ты снова пишешь, поэтому автоответ выключен. Никто не писал."
    ], "only switching off"
    assert app.services.ai.factory.keys == []


async def test_the_test_modes_with_the_bot_itself_are_not_free(connected: App) -> None:
    """Echo and Socrates in the bot's own chat went on after the trial, and Socrates cost requests of the AI."""
    app = connected
    await everything_on(app, OWNER_ID)
    await pro_is_over(app)
    await app.owner.send("привет")
    await asyncio.sleep(0.3)
    assert OVER in dm_texts(app)[-1] and "привет" not in dm_texts(app)
    assert app.services.ai.factory.keys == []


async def test_no_command_works_for_free(connected: App) -> None:
    app = connected
    await pro_is_over(app)
    registry = app.services.registry
    commands = {name for feature in registry.features() for name in feature.commands}
    for name in sorted(commands):
        spec = registry.get(name)
        assert spec is not None
        if name == "help" or spec.turns_off or ChatKind.PRIVATE not in spec.contexts:
            continue
        await app.owner.send(f".{name} 1")
        assert OVER in dm_texts(app)[-1], name


async def test_an_answer_in_ghost_mode_needs_pro_when_it_is_sent(connected: App) -> None:
    app = connected
    await app.owner_in_business_chat().send(".ghost")
    await app.partner_in_business_chat().send("привет")
    copy = next(m for m in reversed(app.owner_dm().messages) if m.from_user.is_bot and "привет" in (m.text or ""))
    await press(app, OWNER_ID, copy, GhostCb(action="reply", chat_id=PARTNER_ID, message_id=copy.message_id).pack())
    await pro_is_over(app)
    await app.owner.send("ответ бесплатно")
    assert OVER in dm_texts(app)[-1]
    assert "ответ бесплатно" not in [m.text for m in app.partner_in_business_chat().chat.messages]


@pytest.mark.parametrize("action", ["list", "opt", "custom", "build"])
async def test_the_archive_is_not_given_by_its_buttons(connected: App, action: str) -> None:
    app = connected
    await app.partner_in_business_chat().send("секретный текст")
    await app.owner.send("/menu")
    await pro_is_over(app)
    before = len(app.env.calls)
    await press(app, OWNER_ID, last_menu(app), ArcCb(action=action, chat_id=PARTNER_ID).pack())
    names = [type(call).__name__ for call in list(app.env.calls)[before:]]
    assert "SendDocument" not in names and "AnswerCallbackQuery" in names
    assert any(OVER in (getattr(call, "text", "") or "") for call in list(app.env.calls)[before:])


@pytest.mark.parametrize("action", ["echo", "sokrat"])
async def test_the_buttons_of_a_chat_switch_nothing_on(connected: App, action: str) -> None:
    app = connected
    await app.owner.send("/menu")
    user_id = await pro_is_over(app)
    await press(app, OWNER_ID, last_menu(app), ChatCb(action=action, chat_id=PARTNER_ID).pack())
    assert not await app.services.modes.is_active(user_id, PARTNER_ID, action)


async def test_running_tasks_stop_with_pro(connected: App) -> None:
    app = connected
    await app.owner_in_business_chat().send(".print 10")
    user_id = await owner_user_id(app)
    assert app.services.tasks.find(user_id)
    assert await app.services.pro.stop_unpaid(app.services.tasks, app.services.users) == 0 and app.services.tasks.find(user_id)
    await pro_is_over(app)
    assert await app.services.pro.stop_unpaid(app.services.tasks, app.services.users) == 1 and not app.services.tasks.find(user_id)


async def test_deleting_stops_the_second_pro_ends(connected: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """A passed check is remembered for a minute, but not for longer than Pro lasts."""
    app = connected
    user_id = await owner_user_id(app)
    await app.services.modes.set(user_id, PARTNER_ID, "ban", True, {"words": ["привет"]})
    await app.services.settings.set_many(user_id, {"pro.trial_used": True, "pro.until": int(time.time()) + 2})
    await app.partner_in_business_chat().send("привет")
    assert len(app.env.calls.all(DeleteBusinessMessages)) == 1
    await asyncio.sleep(2.1)
    await app.partner_in_business_chat().send("привет")
    assert len(app.env.calls.all(DeleteBusinessMessages)) == 1


async def test_deleting_all_data_does_not_give_another_trial(connected: App) -> None:
    app = connected
    await app.services.privacy.wipe_user(await pro_is_over(app))
    await app.owner.send("/start")
    await app.owner.send(".afk")
    assert OVER in dm_texts(app)[-1]


def given_for_free(app: App, since: int) -> list[str]:
    """Everything that is worth paying for: messages in the chats of the owner, files, answers of the AI."""
    calls = list(app.env.calls)[since:]
    chats = [call for call in calls if getattr(call, "business_connection_id", None) and type(call).__name__ != "GetBusinessConnection"]
    found = [type(call).__name__ for call in chats]
    found += [type(call).__name__ for call in calls if type(call).__name__ in {"SendDocument", "SendVoice", "SendVideoNote", "SendAudio"}]
    return found + ["AI"] * len(app.services.ai.factory.keys)


async def test_no_button_gives_anything_for_free(connected: App) -> None:
    """A robot presses every button of the whole bot after the trial."""
    app = connected
    await app.partner_in_business_chat().send("секретный текст")
    await app.owner.send(".sokrat")
    for command in ("/menu", "/settings", "/help", "/pro"):
        await app.owner.send(command)
    user_id = await pro_is_over(app)
    await app.services.switch.modes_off(user_id)
    before = len(app.env.calls)
    report = await crawl(app, OWNER_ID)
    assert not report.problems and len(report.pressed) > 100
    assert given_for_free(app, before) == []
    assert not app.services.tasks.find(user_id)


async def test_no_command_works_for_free_in_a_chat_with_a_person(connected: App) -> None:
    app = connected
    user_id = await pro_is_over(app)
    before, registry = len(app.env.calls), app.services.registry
    for feature in registry.features():
        for name in feature.commands:
            spec = registry.get(name)
            if spec is None or name == "help" or spec.turns_off or ChatKind.BUSINESS not in spec.contexts:
                continue
            for arguments in ("", " 5", " привет = 5", " 5 10 привет"):
                await app.owner_in_business_chat().send(f".{name}{arguments}")
                assert OVER in dm_texts(app)[-1], name
    assert [call for call in given_for_free(app, before) if call != "DeleteBusinessMessages"] == [], "only the command itself goes"
    assert await app.services.modes.disable_all(user_id) == 0 and not app.services.tasks.find(user_id)


async def test_no_command_works_for_free_in_a_group(connected: App) -> None:
    app = connected
    await pro_is_over(app)
    registry = app.services.registry
    names = [name for feature in registry.features() for name in feature.commands]
    tried = 0
    for name in names:
        spec = registry.get(name)
        if spec is None or name == "help" or spec.turns_off or ChatKind.GROUP not in spec.contexts:
            continue
        await app.owner.in_(GROUP_ID).send(f".{name} привет 5")
        assert OVER in (app.env.chat(GROUP_ID).messages[-1].text or ""), name
        tried += 1
    assert tried > 5


async def test_the_test_of_the_ai_is_not_free(connected: App) -> None:
    app = connected
    await app.owner.send("/menu")
    await pro_is_over(app)
    answers = await press(app, OWNER_ID, last_menu(app), "ai:test:")
    assert OVER in (answers[-1].text or "") and app.services.ai.factory.keys == []


async def test_the_key_of_the_bot_works_only_with_the_model_of_the_bot(connected: App) -> None:
    """Anybody could name the most expensive model there is, and the owner of the bot paid for it."""
    app = connected
    user_id = await owner_user_id(app)
    await app.services.ai.set_model(user_id, "the-most-expensive-model")
    resolved = await app.services.ai.resolve(user_id)
    assert resolved is not None and resolved.model == app.config.ai_model
    assert (await app.services.ai.view(user_id)).model == app.config.ai_model
    await app.owner.send("/menu")
    answers = await press(app, OWNER_ID, last_menu(app), "ai:model:")
    assert "свой ключ" in (answers[-1].text or "").lower()
    await press(app, OWNER_ID, last_menu(app), "n:ai_settings")
    assert "ai:model:" not in callback_buttons(last_menu(app))


async def test_a_wipe_does_not_give_more_guesses_of_promo_codes(connected: App) -> None:
    app = connected
    growth, users = app.services.growth, app.services.users
    await growth.create_code("SECRET", 30, 100)
    await pro_is_over(app)
    await app.partner.send("/start")  # not the newest person in the database: the wipe used to give a new number
    for number in range(WRONG_CODES):
        user = await users.get_by_telegram_id(OWNER_ID)
        assert user is not None and (await growth.use_code(user, f"GUESS{number}")).status == "not_found"
        await app.services.privacy.wipe_user(user.id)
    user = await users.get_by_telegram_id(OWNER_ID)
    assert user is not None and (await growth.use_code(user, "SECRET")).status == "too_many"


async def test_ones_own_ai_key_does_not_replace_pro(connected: App) -> None:
    app = connected
    app.services.secrets._fernet = Fernet(Fernet.generate_key())
    await app.owner.send("/menu")
    await press(app, OWNER_ID, last_menu(app), "ai:key:")
    await press(app, OWNER_ID, last_menu(app), "ai:svc:gemini")  # the question is open, and then Pro ends
    user_id = await pro_is_over(app)
    await app.owner.send("AIzaSy-a-key-of-my-own-0123456789")
    assert OVER in dm_texts(app)[-1]
    assert (await app.services.ai.view(user_id)).key_state != "own"
    await app.services.ai.set_api_key(user_id, "AIzaSy-a-key-of-my-own-0123456789")  # or it was there before
    await app.owner.send('.roast "опаздывает"')
    assert OVER in dm_texts(app)[-1]
    await app.services.modes.set(user_id, PARTNER_ID, "twin", True, {"samples": ["ну да"] * 10})
    app.services.twin_mode.debounce = 0.01
    await app.partner_in_business_chat().send("привет")
    await asyncio.sleep(0.2)
    assert not app.services.ai.factory.provider.requests
    await app.services.ai.delete_api_key(user_id)
    await app.owner.send("/menu")
    answers = await press(app, OWNER_ID, last_menu(app), "ai:key:")
    assert OVER in (answers[-1].text or "")
