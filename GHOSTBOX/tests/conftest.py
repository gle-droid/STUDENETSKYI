"""Shared fixtures: an isolated GHOSTBOX (real routers, services and SQLite) on a fake Telegram.

The fake Telegram is aiogram's own integration toolkit (`aiogram.test`): updates go through
the real Dispatcher, filters, middlewares and FSM, and every Bot API call is answered by an
in-memory world, so no network and no real token are needed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from aiogram import Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.test import Blueprint, BotTestEnvironment, detach_router
from aiogram.types import BusinessBotRights

from app.commands.implementations import build_registry
from app.config import Settings, load_settings
from app.container import Services, build_services
from app.database.database import Database
from app.main import configure_dispatcher
from app.middlewares.context import ThrottleMiddleware
from app.services.sokrat_service import load_styles

OWNER_ID = 1001
PARTNER_ID = 2002
MEMBER_ID = 3003
CONNECTION_ID = "bc-ghost"
GROUP_ID = -100500

FULL_RIGHTS = BusinessBotRights(
    can_reply=True,
    can_read_messages=True,
    can_delete_sent_messages=True,
    can_delete_all_messages=True,
)


@pytest.fixture
def config_overrides() -> dict[str, object]:
    """Override in a test module to change settings (e.g. turn on AI)."""
    return {}


@pytest.fixture
def config(tmp_path: Path, config_overrides: dict[str, object]) -> Settings:
    return load_settings(
        bot_token="4242424242:TEST-TOKEN-FOR-GHOSTBOX-INTEGRATION-OK",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}",
        storage_dir=tmp_path / "storage",
        log_dir=tmp_path / "logs",
        default_language="ru",
        default_timezone="Europe/Kyiv",
        **{
            "ai_provider": "none",
            "ai_allowed_providers": ["anthropic", "openai", "gemini", "openai_compatible"],
            "required_channel": "",
            **config_overrides,
        },
    )


@pytest.fixture
async def db(config: Settings) -> AsyncIterator[Database]:
    database = Database(config.database_url)
    await database.create_all()
    yield database
    await database.dispose()


def make_blueprint(token: str) -> Blueprint:
    blueprint = Blueprint(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
        bot_username="ghostbox_test_bot",
        bot_group_privacy=False,
    )
    owner = blueprint.add_user("Олег", username="oleg", language_code="ru", id=OWNER_ID)
    partner = blueprint.add_user("Марина", username="marina", language_code="ru", id=PARTNER_ID)
    member = blueprint.add_user("Петя", username="petya", language_code="ru", id=MEMBER_ID)
    blueprint.add_private_chat(owner)
    blueprint.add_private_chat(partner)
    blueprint.add_business_connection(owner, id=CONNECTION_ID, rights=FULL_RIGHTS)
    blueprint.add_supergroup(
        "Тестовая группа",
        id=GROUP_ID,
        members={owner: "administrator", member: "member"},
        bot_status="administrator",
    )
    return blueprint


@dataclass
class App:
    env: BotTestEnvironment
    services: Services
    config: Settings

    @property
    def owner(self):  # type: ignore[no-untyped-def]
        return self.env.user(OWNER_ID)

    @property
    def partner(self):  # type: ignore[no-untyped-def]
        return self.env.user(PARTNER_ID)

    def owner_in_business_chat(self):  # type: ignore[no-untyped-def]
        """The owner writing to Марина from their own account (business chat = Марина's id)."""
        return self.env.user(OWNER_ID).in_(PARTNER_ID, business=CONNECTION_ID)

    def partner_in_business_chat(self):  # type: ignore[no-untyped-def]
        return self.env.user(PARTNER_ID).in_(PARTNER_ID, business=CONNECTION_ID)

    def owner_dm(self):  # type: ignore[no-untyped-def]
        return self.env.chat(OWNER_ID)


@pytest.fixture
async def app(config: Settings, db: Database) -> AsyncIterator[App]:
    dp = Dispatcher()
    env = BotTestEnvironment(make_blueprint(config.bot_token.get_secret_value()), dp, default_wait_timeout=3)
    registry = build_registry(config, len(load_styles()))
    services = build_services(config, db, env.bot, registry)
    services.banners.bot_username = "ghostbox_test_bot"
    services.growth.bot_username = "ghostbox_test_bot"
    services.antidelete.bulk_window = 0.05
    from app.handlers import (
        admin,
        ai_menu,
        antichat,
        business,
        business_menu,
        donate,
        errors,
        groups,
        menu,
        print_menu,
        private,
        pro,
        settings,
        start,
        subscribe,
    )

    routers = [
        errors,
        subscribe,
        start,
        admin,
        pro,
        donate,
        business,
        ai_menu,
        antichat,
        settings,
        menu,
        business_menu,
        print_menu,
        groups,
        private,
    ]
    for module in routers:
        detach_router(module.router)
    configure_dispatcher(dp, services, throttle=ThrottleMiddleware(limit=1000, window=1))
    try:
        yield App(env=env, services=services, config=config)
    finally:
        await services.close()
        await env.dispose()
        for module in routers:
            detach_router(module.router)
