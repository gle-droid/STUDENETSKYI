"""All dot-commands in all three kinds of chats, with no, wrong and right arguments.

Each case names the text the user must get, so a command that "does not crash" but answers
something else fails here too.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
from dataclasses import replace

import pytest

from app.i18n import t
from app.i18n.ru import STRINGS
from tests.conftest import GROUP_ID, App
from tests.crawler import ErrorLog
from tests.screens import text_of
from tests.test_ai import FakeFactory
from tests.test_business import connect, modes_on


@pytest.fixture
def trial_from_start() -> bool:
    return True


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"ai_provider": "anthropic", "ai_api_key": "sk-shared-test-key-0123456789", "ai_model": "claude-opus-5-5"}


def pattern(key: str) -> re.Pattern[str]:
    """The Russian text of `key` with any values in place of its {placeholders}."""
    text = html.unescape(re.sub(r"<[^>]+>", "", STRINGS[key])).replace("\n\n", "\n")  # a menu has no blank lines
    parts = re.split(r"\{\w+\}", text)
    return re.compile(".*?".join(re.escape(part) for part in parts), re.DOTALL)


def usage(command: str) -> str:
    return f"usage:{command}"


# (command text, what the user must see: an i18n key, `usage:<command>` or None = only messages in the chat)
COMMON_WRONG = [
    (".spam", usage("spam")), (".spam 0", usage("spam")), (".spam 151", usage("spam")), (".spam -1", usage("spam")),
    ('.spam "a" 1 0.01', usage("spam")), ('.spam "a" 1 2 3', usage("spam")), ('.spam "a', usage("spam")), ('.spam "" 3', usage("spam")),
    (".spam 9999999999999999999", usage("spam")), (f'.spam "{"я" * 4000}" 1', usage("spam")), (".unspam x", usage("unspam")),
    (".unspam", "spam.none"), (".unspam all", "spam.none"), (".unspam все", "spam.none"),
    (".bull 0", usage("bull")), (".bull 7", usage("bull")), (".bull ²", usage("bull")), (".bull del", usage("bull")),
    (".bull del ²", usage("bull")), (".bull del 99", usage("bull")), (".bull add", usage("bull")), (".bull list", "bull.list_empty"),
    (".flip", usage("flip")), (".zalgo", usage("zalgo")), (".morze", usage("morze")), (".morze 👻", "morze.nothing"),
    (".font", "font.list"), (".font мини", usage("font")), (".font комик", usage("font")), (".font готика да", "font.latin_only"),
    (".geo", usage("geo")), (f".geo {'я' * 201}", usage("geo")),
    (".mic кот", usage("mic")), (".mic рация мик", usage("mic")),
    (".say эльф", usage("say")), (".say писк робот", usage("say")), (".say гс кружок", usage("say")),
    (".sound", "sound.empty"), (".sound list", "sound.empty"), (".sound clear", "sound.empty"), (".sound нет такого", "sound.empty"),
    (".sound add", usage("sound")), (".sound add тест", "sound.add_how"), (".sound add тест https://evil.example/x.mp3", "sound.bad_link"),
    (".art list", "art.list"), (".art привет", usage("art")), (".art 🍕", usage("art")), (".art 💀 да", usage("art")),
    (".sound del тест", "sound.not_found"), (".stop x", usage("stop")), (".stop", "stop.none"),
    (".help nope", usage("help")), (".help spam bull", usage("help")), (".help .roast", "feat.roast.desc"), (".help", "help.title"),
]  # fmt: skip
PERSONAL_CASES = [
    (".type", usage("type")), (".anim привет", usage("anim")), (".anim list", "anim.list"),
    (".echo x", usage("echo")), (".unecho", "echo.already_off"), (".echo", "echo.enabled"), (".unecho", "echo.disabled"),
    (".print 0", usage("print")), (".print 99999", usage("print")), (".print 5 5", usage("print")), (".unprint", "print.none"),
    (".unprint x", usage("unprint")), (".unroast", "roast.already_off"), (".unsokrat", "sokrat.already_off"),
    (".sokrat", "sokrat.enabled"), (".unsokrat", "sokrat.disabled"),
    (".antidelete что", usage("antidelete")), (".antidelete on", "antidelete.on"), (".antidelete status", "antidelete.status"),
    (".auto цена", usage("auto")), (".unauto", "auto.already_off"), (".auto", "auto.empty"), (".auto цена = 5", "auto.added"),
    (".auto", "auto.list"), (".unauto нет", "auto.not_found"), (".unauto", "auto.paused"), (".unauto цена", "auto.removed"),
    (".unauto все", "auto.cleared"),
    (".afk до 25:00", usage("afk")), (".unafk", "afk.already_off"), (".afk сплю до 9:00", "afk.on"), (".unafk", "afk.back_nobody"),
    (".antidelete выкл", "antidelete.off"), (".antichat x", usage("antichat")),
]  # fmt: skip
PRIVATE_CASES = [
    *COMMON_WRONG, *PERSONAL_CASES, (".unsay", "say.already_off_here"), (".say", "say.on_here"), (".unsay", "say.off_here"),
    (".unmic", "mic.already_off_here"), (".mic рация", "mic.on_here"), (".unmic", "mic.off_here"), (".print", "print.no_chats"),
    (".antichat", "antichat.need_storage"), (".nosuch", "dispatch.unknown"),
    *[(f".{name}", "dispatch.wrong_context") for name in (
        "meme", "unmeme", "unbull", "ghost", "unghost", "stalk", "unstalk", "mute", "unmute", "antimat", "unantimat",
        "antigif", "unantigif", "nodelete", "unnodelete", "pikmi", "unpikmi", "ban", "unban", "warn", "unwarn",
        "burn", "rhyme", "unrhyme", "roll", "unroll", "twin", "untwin", "recap",
    )],
    ('.bull add "своя"', "bull.added"), (".bull list", "bull.list"), (".bull del 1", "bull.deleted"),
]  # fmt: skip
BUSINESS_CASES = [
    (".recap x", usage("recap")), (".recap", "recap.few"),
    *COMMON_WRONG, *PERSONAL_CASES, (".print", "print.started"), (".unprint", "print.stopped"),
    (".roast", "roast.enabled"), (".unroast", "roast.disabled"), (".meme", "meme.enabled"), (".unmeme", "meme.disabled"),
    (".unmeme", "meme.already_off"), (".meme x", usage("meme")), (".bull", "bull.auto_on_pro"), (".unbull", "bull.auto_off"),
    (".unbull", "bull.auto_not_on"), (".unghost", "ghost.not_on"), (".ghost 5s", usage("ghost")), (".ghost 48h", usage("ghost")),
    (".ghost 0", usage("ghost")), (".ghost", "ghost.on"), (".ghost 5m", "ghost.vanish_on"), (".unghost", "ghost.off"),
    (".stalk", "stalk.not_enough"), (".unstalk", "stalk.not_on"), (".mute 0m", usage("mute")), (".mute @someone 1h", usage("mute")),
    (".unmute", "bmute.not_on"), (".mute 1h", "bmute.done"), (".unmute", "bmute.off"), (".mute", "bmute.done"), (".unmute", "bmute.off"),
    (".unwarn", "warn.not_on"), (".warn 0", usage("warn")), (".warn 101", usage("warn")), (".warn x", usage("warn")),
    (".warn 3", "warn.on"), (".unwarn", "warn.off"),
    (".unantimat", "antimat.not_on"), (".antimat x", usage("antimat")), (".antimat", "antimat.on"), (".antimat все", "antimat.on_all"),
    (".unantigif", "antigif.not_on"), (".antigif x", usage("antigif")), (".antigif он", "antigif.on"), (".antigif", "antigif.on_all"),
    (".unantigif", "antigif.off"),
    (".unnodelete", "nodelete.not_on"), (".nodelete", "nodelete.on"), (".unnodelete", "nodelete.off"),
    (".unmic", "mic.already_off"), (".mic рация", "mic.on"), (".mic", "mic.on"), (".unmic", "mic.off"),
    (".unsay", "say.already_off"), (".say демон", "say.on"), (".say гс робот", "say.on"), (".say", "say.on"), (".unsay", "say.off"),
    (".unantimat", "antimat.off"), (".ban", "ban.empty"), (".unban спам", "ban.empty"), (f".ban {'я' * 200}", usage("ban")),
    (".ban *", usage("ban")), (".ban займ*", "ban.added"), (".ban займ*", "ban.exists"), (".ban", "ban.list"),
    (".unrhyme", "rhyme.already_off"), (".rhyme", "rhyme.enabled"), (".анрифма", "rhyme.disabled"), (".roll", "usage.role"),
    (".unroll", "role.already_off"), (".role космонавт", "usage.role"), (".roll Бабка", "role.enabled"), (".unroll", "role.disabled"),
    (".untwin", "twin.already_off"), (".twin x", usage("twin")), (".twin", "twin.few_messages"),
    (".burn", usage("burn")), (".burn 30 sec", usage("burn")), (".burn 3 days эй", usage("burn")), (".burn 1s эй", usage("burn")),
    (".del", usage("del")), (".del 0", usage("del")), (".del 101", usage("del")), (".del x", usage("del")), (".del 1", "del.nothing"),
    (".unban нет", "ban.not_found"), (".unban займ*", "ban.removed"), (".ban раз", "ban.added"), (".unban все", "ban.cleared"),
]  # fmt: skip
GROUP_CASES = [
    *COMMON_WRONG,
    *[(f".{name}", "dispatch.wrong_context") for name in (
        "afk", "unafk", "auto", "unauto", "echo", "unecho", "print", "unprint", "unroast", "meme", "unmeme", "sokrat", "unsokrat", "unbull",
        "antidelete", "antichat", "ghost", "unghost", "stalk", "unstalk", "antimat", "unantimat",
        "antigif", "unantigif", "nodelete", "unnodelete", "pikmi", "unpikmi", "ban", "unban", "warn", "unwarn",
        "burn", "rhyme", "unrhyme", "roll", "unroll", "twin", "untwin", "unsay", "unmic", "del", "recap",
    )],
    (".say", "say.reply_to_voice"), (".mic", "mic.reply_to_recording"),
    (".roast", "roast.no_context"), (".mute", usage("mute")), (".mute @petya", usage("mute")), (".mute @nobody 1h", "mute.not_found"),
    (".mute @oleg 1h", "mute.cannot_self"), (".mute @petya 1h спам", "mute.done_reason"), (".unmute @petya", "mute.unmuted"),
    (".mute 3003 1h", "mute.done"), (".unmute @petya", "mute.unmuted"), (".unmute", "usage.target"),
]  # fmt: skip


def expected(key: str) -> re.Pattern[str]:
    if key.startswith("usage:"):
        name = key.removeprefix("usage:")
        return re.compile(r"⚠️ .*Синтаксис.*" + re.escape(f".{name}"), re.DOTALL)
    return pattern(key)


async def run_cases(app: App, send, chats, cases) -> list[str]:  # type: ignore[no-untyped-def]
    """Send each command and look for its answer in `chats` (some answers of group commands go to the DM)."""
    problems = []
    log = ErrorLog()
    logging.getLogger().addHandler(log)
    try:
        for command, key in cases:
            app.services.dispatcher._last_use.clear()  # cooldowns have their own tests
            log.lines.clear()
            seen = {(chat.id, m.message_id) for chat in chats for m in chat.messages}
            await send(command)
            new = [m for chat in chats for m in chat.messages if (chat.id, m.message_id) not in seen]
            answers = [text_of(m).replace("\n\n", "\n") for m in new if m.from_user and m.from_user.is_bot]
            if log.lines:
                problems.append(f"{command[:50]}: {log.lines[0][:200]}")
            elif not any(expected(key).search(text) for text in answers):
                problems.append(f"{command[:50]}: expected {key}, got {[text[:120] for text in answers]}")
    finally:
        logging.getLogger().removeHandler(log)
    return problems


@pytest.fixture
def fake_ai(app: App) -> FakeFactory:
    factory = FakeFactory()
    app.services.ai.factory = factory  # type: ignore[assignment]
    return factory


async def test_private_chat(app: App, fake_ai: FakeFactory) -> None:
    await connect(app)
    problems = await run_cases(app, app.owner.send, [app.owner_dm()], PRIVATE_CASES)
    assert not problems, "\n".join(problems)


async def test_business_chat(app: App, fake_ai: FakeFactory) -> None:
    await connect(app)
    chat = app.owner_in_business_chat()
    problems = await run_cases(app, chat.send, [app.owner_dm()], BUSINESS_CASES)
    assert not problems, "\n".join(problems)
    in_chat = [m.text for m in chat.chat.messages if m.sender_business_bot is not None]
    warning = "⚠️ Предупреждение. Можешь написать ещё 3 сообщения, потом мут."  # `.warn 3`: this one is for the other person
    assert in_chat == [warning], f"service texts must not appear in the partner's chat: {in_chat}"


async def test_group(app: App, fake_ai: FakeFactory) -> None:
    await app.owner.send("/start")
    await app.env.user(3003).in_(GROUP_ID).send("привет всем")
    chats = [app.env.chat(GROUP_ID), app.owner_dm()]
    problems = await run_cases(app, app.owner.in_(GROUP_ID).send, chats, GROUP_CASES)
    assert not problems, "\n".join(problems)


async def test_every_command_is_covered(app: App) -> None:
    """A new command has to be added to the matrix."""
    tested = {case[0].split()[0].lstrip(".") for case in [*PRIVATE_CASES, *BUSINESS_CASES, *GROUP_CASES]}
    assert {spec.name for spec in app.services.registry.commands(include_hidden=True)} <= tested


def test_spam_in_a_group_keeps_to_the_limit_of_telegram(app: App) -> None:
    """About 20 messages a minute per group, whatever interval is asked for."""
    assert app.services.spam.effective_interval("group", 0.1) == 3.0
    assert app.services.spam.effective_interval("group", 10) == 10
    assert app.services.spam.effective_interval("business", 0.1) == 0.1


async def test_working_spam_in_each_chat(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.spam_service.GROUP_MIN_INTERVAL", 0.2)  # the real pace is checked above
    await connect(app)
    for send, chat in (
        (app.owner.send, app.owner_dm()),
        (app.owner_in_business_chat().send, app.owner_in_business_chat().chat),
        (app.owner.in_(GROUP_ID).send, app.env.chat(GROUP_ID)),
    ):
        app.services.dispatcher._last_use.clear()
        await send('.spam "эй, <b>ты</b> & я" 3 0.1')
        for _ in range(200):  # a group gets its messages slower
            if not app.services.tasks.count():
                break
            await asyncio.sleep(0.05)
        texts = [m.text for m in chat.messages if m.text == "эй, <b>ты</b> & я"]
        assert len(texts) == 3, f"{chat.id}: {texts}"


async def test_commands_with_a_missing_ai_key(app: App) -> None:
    app.services.ai.config = app.services.ai.config.model_copy(update={"ai_api_key": None})
    await connect(app)
    problems = await run_cases(
        app,
        app.owner_in_business_chat().send,
        [app.owner_dm()],
        [(".roast", "dispatch.need_ai"), (".sokrat", "dispatch.need_ai"), (".meme", "meme.enabled")],
    )
    assert not problems, "\n".join(problems)


async def test_member_without_rights_cannot_use_admin_commands(app: App) -> None:
    member = app.env.user(3003).in_(GROUP_ID)
    await member.send("я тут")
    problems = await run_cases(
        app,
        member.send,
        [app.env.chat(GROUP_ID)],
        [
            ('.spam "x" 5', "dispatch.need_group_admin"),
            (".mute @oleg 1h", "dispatch.need_restrict"),
            (".unmute @oleg", "dispatch.need_restrict"),
        ],
    )
    assert not problems, "\n".join(problems)
    assert not app.services.tasks.count()


async def test_partner_cannot_run_commands_of_the_owner(app: App) -> None:
    await connect(app)
    partner = app.partner_in_business_chat()
    for spec in app.services.registry.commands(include_hidden=True):
        await partner.send(f".{spec.name}")
        await partner.send(f'.{spec.name} "x" 5')
    assert not await modes_on(app)
    assert not app.services.tasks.count()
    assert not [m for m in partner.chat.messages if m.sender_business_bot is not None]


def test_texts_used_here_exist() -> None:
    for _, key in [*PRIVATE_CASES, *BUSINESS_CASES, *GROUP_CASES]:
        if not key.startswith("usage:"):
            assert t("ru", key) or key in STRINGS


async def test_a_bug_in_reading_the_arguments_shows_the_usage(
    app: App, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    await app.owner.send("/start")
    registry = app.services.registry
    monkeypatch.setitem(registry._commands, "bull", replace(registry.get("bull"), parse=lambda parsed: 1 / 0))
    await app.owner.send(".bull 3")
    assert expected(usage("bull")).search(app.owner_dm().messages[-1].text)
    assert "cannot parse the arguments of .bull" in caplog.text
