"""Groups: .mute/.unmute need admin rights; the bot restricts through restrictChatMember."""

from __future__ import annotations

from aiogram.methods import RestrictChatMember

from tests.conftest import GROUP_ID, MEMBER_ID, OWNER_ID, App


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
