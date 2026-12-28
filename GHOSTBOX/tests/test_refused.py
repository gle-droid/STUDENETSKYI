"""A command that was not carried out leaves a line in the log with the reason: «nothing happens» can then be explained."""

from __future__ import annotations

import logging

import pytest

from tests.conftest import PARTNER_ID, App
from tests.test_business import connect, dm_texts, owner_user_id


def refusals(caplog: pytest.LogCaptureFixture) -> list[str]:
    lines = [record.getMessage() for record in caplog.records if "status=refused" in record.getMessage()]
    return [line.split("action=")[1].split(" status=")[0] + " " + line.split("'why': '")[1].split("'")[0] for line in lines]


async def test_every_refusal_is_in_the_log(app: App, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    caplog.set_level(logging.INFO, logger="ghostbox.audit")
    await connect(app)
    user_id = await owner_user_id(app)
    settings, chat = app.services.settings, app.owner_in_business_chat()
    await chat.send(".afk секретная причина до 25:00")
    await settings.set(user_id, "commands.disabled", ["afk"])
    await chat.send(".afk")
    await settings.set(user_id, "commands.disabled", [])
    await app.services.business.set_chat_allowed(user_id, PARTNER_ID, False)
    await chat.send(".afk")
    await app.services.business.set_chat_allowed(user_id, PARTNER_ID, True)
    with monkeypatch.context() as patch:
        patch.setattr("app.services.business_service.ConnectionInfo.can", lambda self, right: right != "can_reply")
        await chat.send(".afk")
        await chat.send(".echo")
    assert refusals(caplog) == [
        "command.afk usage.afk",
        "command.afk dispatch.disabled",
        "command.afk dispatch.chat_not_allowed",
        "command.afk dispatch.need_reply_right",
        "command.echo dispatch.need_reply_right",
    ]
    assert "секретная" not in caplog.text


async def test_without_the_channel_or_pro(app: App, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    caplog.set_level(logging.INFO, logger="ghostbox.audit")
    await connect(app)

    async def no(*_: object) -> bool:
        return False

    with monkeypatch.context() as patch:
        patch.setattr(app.services.channel, "allows", no)
        await app.owner_in_business_chat().send(".afk")
    with monkeypatch.context() as patch:
        patch.setattr(app.services.pro, "has_access", no)
        await app.owner_in_business_chat().send(".afk")
    assert refusals(caplog) == ["command.afk sub.required", "command.afk pro.required"]
    assert "Pro" in dm_texts(app)[-1]
