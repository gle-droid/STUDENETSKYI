"""Every inline button reachable from the menus works, in both languages and for every kind of user."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from app.services.settings_service import SettingsService
from tests.conftest import MEMBER_ID, OWNER_ID, PARTNER_ID, App
from tests.crawler import crawl
from tests.test_business import connect, owner_user_id


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {"admin_ids": [OWNER_ID], "encryption_key": Fernet.generate_key().decode()}


async def fill(app: App) -> None:
    """A user with everything: a connected account, stored messages, running tasks, ghost copies, sounds."""
    await connect(app)
    chat, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    user_id = await owner_user_id(app)
    await app.services.settings.set(user_id, "storage.enabled", True)
    await app.services.settings.set(user_id, "antidelete.enabled", True)
    await app.services.settings.set(user_id, "sound.custom", ["тест\tfile-id"])
    for index in range(3):
        await partner.send(f"сообщение {index}")
    await chat.send(".ghost")
    await partner.send("прочитай меня")
    await chat.send(".print 5")
    await app.owner.send(".sound clear")
    await app.owner.send(".print")
    await app.owner.send(".antichat")
    await app.owner.send(".help spam")


@pytest.mark.parametrize("lang", ["ru", "en"])
async def test_every_button_of_a_connected_admin(app: App, lang: str) -> None:
    await fill(app)
    settings: SettingsService = app.services.settings
    await settings.set(await owner_user_id(app), "lang", lang)
    await app.owner.send("/admin")
    await app.owner.send("/pro")
    await app.owner.send("/settings")
    await app.owner.send("/menu")
    report = await crawl(app, OWNER_ID)
    assert not report.problems, "\n".join(report.problems)
    assert len(report.pressed) > 100, report.pressed


@pytest.mark.parametrize("lang", ["ru", "en"])
async def test_every_button_of_a_new_user(app: App, lang: str) -> None:
    member = app.env.user(MEMBER_ID)
    app.env.add_private_chat(MEMBER_ID)
    await member.send("/start")
    user = await app.services.users.get_by_telegram_id(MEMBER_ID)
    assert user is not None
    await app.services.settings.set(user.id, "lang", lang)
    await member.send("/menu")
    report = await crawl(app, MEMBER_ID)
    assert not report.problems, "\n".join(report.problems)
    assert len(report.pressed) > 70, report.pressed
    assert not any(data.startswith("n:admin") for data in report.pressed), "the admin section is only for the admin"


async def test_every_button_after_the_trial_is_over(app: App) -> None:
    await app.partner.send("/start")
    user = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert user is not None
    await app.services.settings.set(user.id, "pro.until", 1)
    await app.partner.send("/menu")
    report = await crawl(app, PARTNER_ID)
    assert not report.problems, "\n".join(report.problems)
