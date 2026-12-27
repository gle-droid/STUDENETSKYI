"""Buttons with data the bot never showed: stale, forged, somebody else's ids, absurd numbers.

A modified client can send any callback data, so every handler must survive it: no crash, no
endless spinner, and nothing of another user is read or changed.
"""

from __future__ import annotations

import logging

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import ReadBusinessMessage

from app.database.repositories import MessageRepo
from app.services.chat_modes import ECHO
from tests.conftest import CONNECTION_ID, OWNER_ID, PARTNER_ID, App
from tests.crawler import GENERIC_ERRORS, ErrorLog, press
from tests.screens import last_menu, text_of
from tests.test_business import connect, owner_user_id

HUGE = 10**17
FORGED = [
    # unknown targets and keys
    "n:nowhere", "n:", "c:nope", "f:nope:show", "f:spam:nope", "s:nope:", "s:lang:xx", "s:feat:nope", "s:retention:abc",
    "s:retention:-5", "s:retention:0", "s:retention:99999", "s:retention:²", "s:tz:x", "s:bull:9", "s:spam_int:-1", "s:print_min:9999",
    "ch:nope:1:0", "t:nope:1", "ai:nope:", "ar:nope:1:all:1", "gh:nope:1:1", "snd:nope",
    "me:nope:1:0:0", "me:send:1:0:1", f"me:send:{PARTNER_ID}:0:99", f"me:more:{HUGE}:0:0", "me:close:0:0:0", f"me:send:{10**40}:0:1",
    # numbers out of range
    f"ch:open:{HUGE}:0", f"ch:list:0:{HUGE}", "ch:list:0:-1", "ch:list:0:-100", f"ch:open:-{HUGE}:-3",
    f"t:stop:{HUGE}", "t:stop:-1", f"pr:{HUGE}:0:5", "pr:0:-1:0", f"pr:0:{HUGE}:0", "pr:0:0:-5", f"pr:{PARTNER_ID}:0:{HUGE}",
    f"pr:{PARTNER_ID}:0:-1", f"gh:read:{HUGE}:{HUGE}", f"gh:reply:{HUGE}:1", "gh:read:0:0",
    # archive periods
    f"ar:opt:{PARTNER_ID}:zzz:1", f"ar:opt:{PARTNER_ID}:-1:1", f"ar:opt:{PARTNER_ID}:99999999999:1", f"ar:build:{PARTNER_ID}:zzz:1",
    f"ar:build:{PARTNER_ID}:99999999999:1", f"ar:build:{PARTNER_ID}:20260101-20250101:1", f"ar:build:{PARTNER_ID}:c0_{HUGE}:1",
    f"ar:build:{PARTNER_ID}:c-{HUGE}_{HUGE}:1", f"ar:build:{PARTNER_ID}:c:1", f"ar:build:{PARTNER_ID}:c1:1", f"ar:build:{HUGE}:all:1",
    f"ar:opt:{PARTNER_ID}:all:77", f"ch:list:0:{10**40}", f"ch:open:{10**40}:0", f"t:stop:{10**40}", "pr:0:0:0:0",
    # not our format at all
    "", "garbage", "n", "ch:open:abc:0", "ch:open:1", "x" * 64, "☠️", "s:lang:ru:extra", "ch:open:1:2:3:4",
]  # fmt: skip


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"admin_ids": [OWNER_ID]}


async def test_forged_buttons_never_break_anything(app: App) -> None:
    await connect(app)
    await app.services.settings.set(await owner_user_id(app), "storage.enabled", True)
    await app.partner_in_business_chat().send("привет")
    await app.owner.send("/menu")
    menu = last_menu(app)
    app.env.on(ReadBusinessMessage).raises(TelegramBadRequest, "Bad Request: chat not found")
    log = ErrorLog()
    logging.getLogger().addHandler(log)
    problems = []
    try:
        for data in FORGED:
            log.lines.clear()
            answers = await press(app, OWNER_ID, menu, data)
            if log.lines:
                problems.append(f"{data!r}: {log.lines[0]}")
            elif not answers:
                problems.append(f"{data!r}: no answer, the button keeps spinning")
            elif any((a.text or "") in GENERIC_ERRORS for a in answers):
                problems.append(f"{data!r}: generic error alert")
    finally:
        logging.getLogger().removeHandler(log)
    assert not problems, "\n".join(problems)


async def test_buttons_of_another_user_do_nothing(app: App) -> None:
    """The partner presses buttons with the owner's chat ids and task ids."""
    await connect(app)
    owner_id = await owner_user_id(app)
    await app.services.settings.set(owner_id, "storage.enabled", True)
    await app.partner_in_business_chat().send("секрет")
    await app.owner_in_business_chat().send(".print 5")
    tasks = app.services.tasks.find(owner_id)
    assert len(tasks) == 1
    await app.partner.send("/start")
    await app.partner.send("/menu")
    menu = last_menu(app, PARTNER_ID)
    before = (await app.services.business.get_chat(owner_id, PARTNER_ID)).is_allowed
    for data in (
        f"ch:block:{PARTNER_ID}:0",
        f"ch:echo:{PARTNER_ID}:0",
        f"ch:sokrat:{PARTNER_ID}:0",
        f"ch:clear_yes:{PARTNER_ID}:0",
        f"ch:allow_now:{PARTNER_ID}:0",
        f"t:stop:{tasks[0].task_id}",
        "t:stopall:0",
        f"pr:{PARTNER_ID}:0:5",
        f"gh:read:{PARTNER_ID}:1",
        f"ar:build:{PARTNER_ID}:all:1",
        f"ar:opt:{PARTNER_ID}:all:1",
        "n:admin",
        "n:admin_users",
        "n:admin_backup",
        "n:admin_restore",
        "n:admin_codes",
        "n:admin_code_new",
        "pc:show:1",
        "pc:delete_yes:1",
    ):
        await press(app, PARTNER_ID, menu, data)
    assert (await app.services.business.get_chat(owner_id, PARTNER_ID)).is_allowed == before
    assert not await app.services.modes.is_enabled(owner_id, PARTNER_ID, ECHO)
    async with app.services.db.session() as s:
        assert await MessageRepo(s).count(owner_id, PARTNER_ID) == 1, "the owner's messages are still there"
    assert len(app.services.tasks.find(owner_id)) == 1, "the owner's task still runs"
    texts = "\n".join(text_of(m) for m in app.env.chat(PARTNER_ID).messages if m.from_user.is_bot)
    assert "секрет" not in texts and "Подключили бота" not in texts, "the second is on the admin screen"
    assert not [m for m in app.env.chat(PARTNER_ID).messages if m.document], "no archive and no backup for a stranger"
    assert CONNECTION_ID not in texts
