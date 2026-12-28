"""Shared fixtures: an isolated GHOSTBOX (real routers, services and SQLite) on a fake Telegram.

The fake Telegram is aiogram's own integration toolkit (`aiogram.test`): updates go through
the real Dispatcher, filters, middlewares and FSM, and every Bot API call is answered by an
in-memory world, so no network and no real token are needed.

The same tests run on PostgreSQL when TEST_DATABASE_URL names a server where databases may be created:
`TEST_DATABASE_URL=postgresql+asyncpg://user:password@127.0.0.1:5432/postgres pytest`.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.test import Blueprint, BotTestEnvironment, detach_router
from aiogram.types import BusinessBotRights
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.commands.implementations import build_registry
from app.config import Settings, load_settings
from app.container import Services, build_services
from app.database.database import Database
from app.integrations import ai_provider, telegram
from app.main import configure_dispatcher, restore_state
from app.middlewares.context import ThrottleMiddleware

OWNER_ID = 1001
PARTNER_ID = 2002
MEMBER_ID = 3003
CONNECTION_ID = "bc-ghost"
PARTNER_CONNECTION_ID = "bc-partner"  # used only by the tests where both people have the bot
GROUP_ID = -100500

SERVER = os.environ.get("TEST_DATABASE_URL", "")
sqlite_only = pytest.mark.skipif(bool(SERVER), reason="about the file of SQLite")

FULL_RIGHTS = BusinessBotRights(
    can_reply=True,
    can_read_messages=True,
    can_delete_sent_messages=True,
    can_delete_all_messages=True,
)


@pytest.fixture(autouse=True)
def only_test_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests see neither the local .env nor the shell's variables: no real key can get into them."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def fast_telegram(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake Telegram needs no pauses: the limiter and the retries have their own tests (test_telegram.py)."""
    monkeypatch.setattr(telegram, "RETRY_DELAY", 0.01)
    monkeypatch.setattr(ai_provider, "RETRY_DELAY", 0.01)
    monkeypatch.setattr(telegram.GLOBAL_LIMITER, "rate", 100_000.0)
    monkeypatch.setattr(telegram.GLOBAL_LIMITER, "capacity", 100_000.0)


@pytest.fixture(autouse=True)
def one_session_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Asking for a second database connection while holding one is a mistake.

    With a hundred people at once everybody would hold one connection and wait for another: nobody could go on.
    """
    session = Database.session
    holders: set[asyncio.Task[object] | None] = set()

    @asynccontextmanager
    async def checked(db: Database) -> AsyncIterator[AsyncSession]:
        task = asyncio.current_task()
        assert task not in holders, "a database session is opened inside another one"
        holders.add(task)
        try:
            async with session(db) as opened:
                yield opened
        finally:
            holders.discard(task)

    monkeypatch.setattr(Database, "session", checked)


@pytest.fixture
def config_overrides() -> dict[str, object]:
    """Override in a test module to change settings (e.g. turn on AI)."""
    return {}


@pytest.fixture
def trial_from_start() -> bool:
    """Override with True where the trial is only a means: people then have it from /start, as if all were connected (see test_trial.py)."""
    return False


def on_server(statement: str) -> None:
    async def execute() -> None:
        engine = create_async_engine(SERVER, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        async with engine.connect() as connection:
            await connection.exec_driver_sql(statement)

    with ThreadPoolExecutor(1) as other_thread:  # this one may have a running event loop
        other_thread.submit(asyncio.run, execute()).result()


@pytest.fixture
def new_database(tmp_path: Path) -> Iterator[Callable[[str], str]]:
    """Addresses of empty databases: `new_database("test")`."""
    created = []

    def create(name: str) -> str:
        if not SERVER:
            return f"sqlite+aiosqlite:///{(tmp_path / name).as_posix()}.db"
        created.append(f"ghostbox_{name}_{uuid4().hex}")
        on_server(f"CREATE DATABASE {created[-1]}")
        return make_url(SERVER).set(database=created[-1]).render_as_string(hide_password=False)

    yield create
    for name in created:
        on_server(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def config(tmp_path: Path, new_database: Callable[[str], str], config_overrides: dict[str, object]) -> Settings:
    return load_settings(
        bot_token="4242424242:TEST-TOKEN-FOR-GHOSTBOX-INTEGRATION-OK",
        database_url=new_database("test"),
        storage_dir=tmp_path / "storage",
        log_dir=tmp_path / "logs",
        default_language="ru",
        default_timezone="Europe/Kyiv",
        **{
            "ai_provider": "none",
            "ai_allowed_providers": ["anthropic", "openai", "gemini", "openai_compatible"],
            "required_channel": "",
            "pro_promo_until": None,  # tests/test_promo.py switches it on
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
    blueprint.add_business_connection(partner, id=PARTNER_CONNECTION_ID, rights=FULL_RIGHTS)
    blueprint.add_supergroup(
        "Тестовая группа",
        id=GROUP_ID,
        members={owner: "administrator", member: "member"},
        bot_status="administrator",
    )
    return blueprint


async def until(condition: Callable[[], bool], seconds: float = 3.0) -> None:
    """Wait for something that happens in the background."""
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.02)


@dataclass
class App:
    env: BotTestEnvironment
    services: Services
    config: Settings
    trial_from_start: bool = False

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

    async def restart(self) -> None:
        """Stop the bot and start it again: only the database, the files and Telegram remember what was before."""
        await self.services.close()
        self.services = make_services(self.config, self.services.db, self.env.bot, self.trial_from_start)
        dispatcher = self.env.dispatcher
        dispatcher["services"] = self.services
        for observer in (dispatcher.message, dispatcher.callback_query):
            for middleware in (*observer.outer_middleware, *observer.middleware):
                if hasattr(middleware, "services"):
                    middleware.services = self.services
        await restore_state(self.services)


def make_services(config: Settings, db: Database, bot: Bot, trial_from_start: bool = False) -> Services:
    services = build_services(config, db, bot, build_registry(config))
    if trial_from_start:
        services.pro.connected = None
    services.growth.bot_username = "ghostbox_test_bot"
    services.antidelete.bulk_window = 0.05
    services.ui.wake_after = ()  # the changes that start a film have their own tests (test_screen.py)
    return services


@pytest.fixture
async def app(config: Settings, db: Database, trial_from_start: bool) -> AsyncIterator[App]:
    dp = Dispatcher()
    env = BotTestEnvironment(make_blueprint(config.bot_token.get_secret_value()), dp, default_wait_timeout=3)
    env.bot.session.middleware(telegram.patient_answers)  # as the real session does
    services = make_services(config, db, env.bot, trial_from_start)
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
        recap,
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
        recap,
        groups,
        private,
    ]
    for module in routers:
        detach_router(module.router)
    configure_dispatcher(dp, services, throttle=ThrottleMiddleware(limit=1000, window=1))
    running = App(env=env, services=services, config=config, trial_from_start=trial_from_start)
    try:
        yield running
    finally:
        await running.services.close()
        await env.dispose()
        for module in routers:
            detach_router(module.router)
