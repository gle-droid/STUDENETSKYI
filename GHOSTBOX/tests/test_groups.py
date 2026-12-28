"""Groups: .mute/.unmute need admin rights; the bot restricts through restrictChatMember."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.methods import GetChatMember, RestrictChatMember, SendMessage

from app.database.repositories import ModerationRepo
from app.services.notify import TaskTarget, notify_target
from tests.conftest import GROUP_ID, MEMBER_ID, OWNER_ID, PARTNER_ID, App
from tests.test_outage import Outage


@pytest.fixture
def trial_from_start() -> bool:
    return True


async def test_admin_mutes_and_unmutes_by_reply(app: App) -> None:
    member = app.env.user(MEMBER_ID).in_(GROUP_ID)
    admin = app.env.user(OWNER_ID).in_(GROUP_ID)
    await member.send("всем привет, купите крипту")
    target = member.chat.messages[-1]
    await admin.reply(target, ".mute 10m спам")
    call = app.env.calls.last(RestrictChatMember)
    assert call.chat_id == GROUP_ID and call.user_id == MEMBER_ID
    assert call.permissions.can_send_messages is False
    assert "ограничен" in (admin.chat.messages[-1].text or "")

    await admin.reply(target, ".unmute")
    assert app.env.calls.last(RestrictChatMember).permissions.can_send_messages is True


async def test_member_cannot_mute(app: App) -> None:
    admin = app.env.user(OWNER_ID).in_(GROUP_ID)
    member = app.env.user(MEMBER_ID).in_(GROUP_ID)
    await admin.send("сообщение админа")
    await member.reply(admin.chat.messages[-1], ".mute 1h")
    assert app.env.calls.count(RestrictChatMember) == 0
    assert "недостаточно прав" in (member.chat.messages[-1].text or "")


async def test_mute_by_username_uses_member_cache(app: App) -> None:
    member = app.env.user(MEMBER_ID).in_(GROUP_ID)
    admin = app.env.user(OWNER_ID).in_(GROUP_ID)
    await member.send("я тут")
    await admin.send(".mute @petya 1h флуд")
    assert app.env.calls.last(RestrictChatMember).user_id == MEMBER_ID


async def test_the_answer_comes_even_if_the_command_was_deleted_meanwhile(app: App) -> None:
    """In some groups another bot removes commands at once."""
    member = app.env.user(MEMBER_ID).in_(GROUP_ID)
    admin = app.env.user(OWNER_ID).in_(GROUP_ID)
    await member.send("я тут")

    class CommandCleaner(BaseRequestMiddleware):
        async def __call__(self, make_request, bot, method):  # type: ignore[no-untyped-def]
            result = await make_request(bot, method)
            if isinstance(method, RestrictChatMember):
                admin.chat.delete_message(admin.chat.messages[-1].message_id)
            return result

    app.env.bot.session.middleware(CommandCleaner())
    await admin.send(".mute @petya 1h флуд")
    assert [m.text for m in admin.chat.messages if m.text == ".mute @petya 1h флуд"] == []
    assert "ограничен" in (admin.chat.messages[-1].text or "")


@pytest.mark.parametrize("error", ["forbidden", "network", "no peer"])
async def test_a_notice_for_a_group_the_bot_was_removed_from_breaks_nothing(app: App, error: str, caplog: pytest.LogCaptureFixture) -> None:
    Outage(app, error, lambda method: isinstance(method, SendMessage))
    target = TaskTarget(1, OWNER_ID, GROUP_ID, "Группа", "group", None, "ru")
    with caplog.at_level("INFO"):
        await notify_target(app.env.bot, target, "задача остановлена")
    assert f"notice not sent to the group {GROUP_ID}" in caplog.text


async def test_ended_mutes_wait_for_the_end_of_an_outage(app: App) -> None:
    """The other records are not even tried while Telegram is down: each of them would wait for the timeout."""
    async with app.services.db.session() as s:
        for user_id in (MEMBER_ID, PARTNER_ID):
            await ModerationRepo(s).create(GROUP_ID, OWNER_ID, user_id, "Имя", None, datetime.now(UTC) - timedelta(seconds=1))
    outage = Outage(app, "network", lambda method: isinstance(method, GetChatMember))
    assert await app.services.moderation.process_expired("ru") == 0
    assert len(outage.failed) == 1
    outage.on = False
    assert await app.services.moderation.process_expired("ru") == 2
    assert await app.services.moderation.process_expired("ru") == 0, "each one ends once"
