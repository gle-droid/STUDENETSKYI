"""Application entry point: build everything, then run long polling or a webhook server."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import signal
from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import TypeVar

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramNetworkError,
    TelegramNotFound,
    TelegramRetryAfter,
    TelegramServerError,
    TelegramUnauthorizedError,
)
from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import SetMyCommands
from aiogram.types import BotCommand, BotCommandScopeAllPrivateChats, BotFullInfo
from alembic import command
from alembic.config import Config as AlembicConfig
from alembic.util import CommandError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.commands.implementations import build_registry
from app.config import BASE_DIR, Settings, get_settings
from app.container import Services, build_services
from app.database.database import Database
from app.i18n import t
from app.integrations.telegram import FloodWaitTooLong, call_with_retry
from app.integrations.telegram_session import TelegramSession
from app.middlewares.context import (
    AccessMiddleware,
    ChannelMiddleware,
    LastUpdateMiddleware,
    LeaveInputMiddleware,
    ThrottleMiddleware,
    UserContextMiddleware,
)
from app.services.promo_service import INVITE, LAST_CALL
from app.utils.logging import setup_logging

logger = logging.getLogger("ghostbox")

T = TypeVar("T")

BOT_COMMANDS = ("start", "menu", "pro", "help", "settings", "simple", "stop", "cancel")
# A hosting stops the bot with SIGTERM and kills it some time later (Railway: RAILWAY_DEPLOYMENT_DRAINING_SECONDS, 30 is enough).
# These seconds are for the updates being handled, the rest of the time is for closing the services and the database.
HANDLERS_TIMEOUT = 12
# Updates handled at the same time, the rest waits at Telegram. After an outage thousands come at once: without a limit
# each takes its share of the memory, the server kills the bot, and the next start gets the same thousands again.
HANDLERS_LIMIT = 300
JOB_DEFAULTS = {"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600}  # a late job runs late instead of being skipped


DAMAGED = (
    "The database file is damaged. GHOSTBOX does not touch it: put a new file name into DATABASE_URL"
    " and fill the new database from the last backup: python -m app.restore_backup <file>."
)
NO_FILE = (
    "The database file cannot be opened or written: check the path in DATABASE_URL and the rights to the folder"
    " (Railway: a volume at /app/storage and the variable RAILWAY_RUN_UID=0)."
)
DATABASE_PROBLEMS = {  # what the error says -> what to do about it
    "can't locate revision": "The database was made by a newer version of GHOSTBOX: run that version or a newer one.",
    "not a database": DAMAGED,
    "malformed": DAMAGED,
    "unable to open database file": NO_FILE,
    "readonly database": NO_FILE,
}


# ---------------------------------------------------------------------- migrations
def alembic_config(config: Settings) -> AlembicConfig:
    cfg = AlembicConfig(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", config.database_url.replace("%", "%%"))
    cfg.attributes["skip_logging"] = True  # keep the app's own logging handlers
    return cfg


def run_migrations(config: Settings) -> None:
    """`alembic upgrade head` (runs before the event loop starts: env.py uses asyncio.run)."""
    try:
        command.upgrade(alembic_config(config), "head")
    except (CommandError, SQLAlchemyError) as exc:
        problem = next((text for sign, text in DATABASE_PROBLEMS.items() if sign in str(exc).lower()), None)
        if problem is None:
            raise
        raise SystemExit(f"{problem} ({str(exc).splitlines()[0]})") from None


# ---------------------------------------------------------------------- wiring
def build_storage(config: Settings) -> BaseStorage:
    if config.redis_url:
        from app.integrations.redis_storage import DialogStorage

        return DialogStorage.connect(config.redis_url)
    return MemoryStorage()


def build_dispatcher(services: Services, storage: BaseStorage) -> Dispatcher:
    dp = Dispatcher(storage=storage)
    configure_dispatcher(dp, services)
    return dp


def configure_dispatcher(dp: Dispatcher, services: Services, throttle: ThrottleMiddleware | None = None) -> None:
    """Attach services, middlewares and routers to a dispatcher (also used by the tests)."""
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
        start,
        subscribe,
    )
    from app.handlers import settings as settings_handlers

    dp["services"] = services

    access = AccessMiddleware(services)
    throttle = throttle or ThrottleMiddleware()
    context = UserContextMiddleware(services)
    channel = ChannelMiddleware(services)
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(access)
        observer.outer_middleware(LeaveInputMiddleware())
        observer.middleware(throttle)
        observer.middleware(context)
        observer.middleware(channel)

    # Order matters: commands first, then input steps of open dialogs (FSM), then menus,
    # and the catch-all handlers for DMs and groups last.
    dp.include_routers(
        errors.router,
        subscribe.router,
        start.router,
        admin.router,
        pro.router,
        donate.router,
        business.router,
        ai_menu.router,
        antichat.router,
        settings_handlers.router,
        menu.router,
        business_menu.router,
        print_menu.router,
        recap.router,
        groups.router,
        private.router,
    )


async def persistently(request: Callable[[], Awaitable[T]]) -> T:
    """Repeat a request the bot cannot start without until Telegram answers: during an outage the bot waits instead of dying."""
    delay = 1.0
    while True:
        try:
            return await request()
        except TelegramRetryAfter as exc:
            pause = float(exc.retry_after)
        except (TelegramNetworkError, TelegramServerError) as exc:
            logger.warning("Telegram is not available: %s", exc)
            pause, delay = delay, min(delay * 2, 60.0)
        logger.warning("next attempt in %.0f s", pause)
        await asyncio.sleep(pause)


async def sign_in(bot: Bot) -> BotFullInfo:
    try:
        return await persistently(bot.get_me)
    except (TelegramUnauthorizedError, TelegramNotFound):
        raise SystemExit(
            "Telegram does not accept BOT_TOKEN: it is mistyped or was revoked. Take the current one from @BotFather."
        ) from None


async def set_commands(bot: Bot) -> None:
    """The "Menu" button. The bot works without it, so a failure is not fatal."""
    for lang in ("ru", "en"):
        commands = [BotCommand(command=name, description=t(lang, f"botcmd.{name}")) for name in BOT_COMMANDS]
        language_code = None if lang == "ru" else lang
        request = SetMyCommands(commands=commands, scope=BotCommandScopeAllPrivateChats(), language_code=language_code)
        try:
            await call_with_retry(lambda request=request: bot(request), max_flood_wait=10)
        except (TelegramAPIError, FloodWaitTooLong) as exc:
            logger.warning("the command menu is not updated: %s", exc)


async def restore_state(services: Services) -> None:
    resumed = await services.tasks.restore({"spam": services.spam.resume, "print": services.typing.resume})
    burning = await services.burn.resume()
    services.store.start_workers()
    requeued = await services.store.requeue_pending()
    removed = await services.archive.purge_tmp(timedelta(0))
    logger.info("restored tasks=%s burning=%s media_requeued=%s tmp_removed=%s", resumed, burning, requeued, removed)


def build_scheduler(services: Services) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC", job_defaults=JOB_DEFAULTS)
    scheduler.add_job(services.moderation.process_expired, "interval", seconds=30, args=[services.config.default_language], id="unmute")
    scheduler.add_job(services.retention.run, "interval", hours=1, id="retention")
    scheduler.add_job(services.ghost.process_vanish, "interval", seconds=15, id="vanish")
    scheduler.add_job(services.afk.end_in_time, "interval", seconds=30, id="afk")
    scheduler.add_job(services.pro.stop_unpaid, "interval", seconds=30, args=[services.tasks, services.users], id="unpaid")
    scheduler.add_job(services.recap.save, "interval", seconds=30, id="recap_save")
    scheduler.add_job(services.recap.weekly, "interval", minutes=10, id="recap_weekly")
    scheduler.add_job(services.maintenance.check_disk, "interval", minutes=10, id="disk")
    scheduler.add_job(services.maintenance.backup, "cron", hour=2, minute=17, id="backup")
    scheduler.add_job(services.pro.remind, "interval", minutes=30, args=[services.bot], id="pro_remind")
    scheduler.add_job(services.promo.tell, "interval", minutes=10, args=[services.bot], id="promo_news")
    # Every ten minutes of the hours it may be sent in: a restart or an outage only delays it. Which day it is, it checks itself.
    kyiv = services.config.default_timezone
    hours = f"{LAST_CALL.start}-{LAST_CALL.stop - 1}"
    scheduler.add_job(services.promo.last_call, "cron", hour=hours, minute="*/10", timezone=kyiv, args=[services.bot], id="promo_last_call")
    hours = f"{INVITE.start}-{INVITE.stop - 1}"
    scheduler.add_job(services.promo.invite, "cron", hour=hours, minute="*/10", timezone=kyiv, args=[services.bot], id="promo_invite")
    return scheduler


def build_bot(config: Settings) -> Bot:
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")  # aiohttp ignores it by default
    kwargs: dict[str, object] = {"proxy": proxy} if proxy else {}
    if config.telegram_api_server:
        kwargs["api"] = TelegramAPIServer.from_base(config.telegram_api_server, is_local=True)
    return Bot(
        token=config.bot_token.get_secret_value(),
        session=TelegramSession(**kwargs),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )


async def check_bot_settings(config: Settings, bot: Bot, me: BotFullInfo) -> None:
    """Business Mode is required for Business updates; group dot-commands need privacy mode off."""
    wanted = {}
    if not me.can_connect_to_business:
        wanted["can_connect_to_business"] = True
    if not me.can_read_all_group_messages:
        wanted["can_read_all_group_messages"] = True
    if not wanted:
        return
    if config.telegram_auto_settings:
        try:
            await bot.set_my_settings(**wanted)
            logger.info("bot settings updated via setMySettings: %s", ", ".join(wanted))
            return
        except TelegramAPIError as exc:
            logger.warning("setMySettings failed: %s", exc)
    if "can_connect_to_business" in wanted:
        logger.warning("Business Mode is off: @BotFather → Bot Settings → Business Mode (or TELEGRAM_AUTO_SETTINGS=true)")
    if "can_read_all_group_messages" in wanted:
        logger.warning("Privacy mode is on: dot-commands in groups work only if the bot is a group admin")


# ---------------------------------------------------------------------- run
async def run(config: Settings) -> None:
    db = Database(config.database_url)
    bot = build_bot(config)
    registry = build_registry(config)
    services = build_services(config, db, bot, registry)
    storage = build_storage(config)
    dp = build_dispatcher(services, storage)
    scheduler = build_scheduler(services)
    try:
        me = await sign_in(bot)
        services.growth.bot_username = me.username or ""
        logger.info("GHOSTBOX %s started as @%s (id %s)", __version__, me.username, me.id)
        await check_bot_settings(config, bot, me)
        await set_commands(bot)
        await restore_state(services)
        if config.admin_ids and me.username:
            owner = [bot, config.admin_ids[0], me.username]  # once an hour until every emoji is there
            scheduler.add_job(services.icons.load, "interval", hours=1, next_run_time=datetime.now(UTC), args=owner, id="icons")
        scheduler.start()
        await services.maintenance.disk.refresh()
        disk = shutil.disk_usage(config.storage_dir)
        logger.info("disk used: %.0f%% (%d of %d MB)", services.maintenance.disk.percent(), disk.used >> 20, disk.total >> 20)
        if config.webhook_url:
            await run_webhook(config, bot, dp)
        else:
            await run_polling(bot, dp)
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)
        await services.close()
        await storage.close()
        await bot.session.close()
        await db.dispose()
        logger.info("GHOSTBOX stopped")


async def run_polling(bot: Bot, dp: Dispatcher) -> None:
    """Until SIGTERM or SIGINT. Then nothing new is taken, and what is being handled gets time to finish."""
    last_update = LastUpdateMiddleware()
    dp.update.outer_middleware(last_update)
    await persistently(lambda: bot.delete_webhook(drop_pending_updates=False))
    await dp.start_polling(
        bot,
        allowed_updates=dp.resolve_used_update_types(),
        tasks_shutdown_timeout=HANDLERS_TIMEOUT,
        tasks_concurrency_limit=HANDLERS_LIMIT,
        close_bot_session=False,  # the services still have something to say, `run` closes it
    )
    if last_update.id is not None:
        # A batch is confirmed only by the request for the next one: without this, Telegram would repeat handled updates after a restart.
        with suppress(TelegramAPIError):
            await bot.get_updates(offset=last_update.id + 1, limit=1, timeout=0, request_timeout=5)


async def run_webhook(config: Settings, bot: Bot, dp: Dispatcher) -> None:
    from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
    from aiohttp import web

    class RequestHandler(SimpleRequestHandler):
        async def handle(self, request: web.Request) -> web.Response:
            while len(self._background_feed_update_tasks) >= HANDLERS_LIMIT:
                await asyncio.wait(self._background_feed_update_tasks, return_when=asyncio.FIRST_COMPLETED)
            if request.transport is None:  # Telegram did not wait for the answer and will send this update again
                return web.Response(status=503)
            return await super().handle(request)

        async def close(self) -> None:
            """The server is stopping: what is being handled gets time to finish. `run` closes the bot's session later."""
            if self._background_feed_update_tasks:
                _, late = await asyncio.wait(self._background_feed_update_tasks, timeout=HANDLERS_TIMEOUT)
                for task in late:
                    task.cancel()
                await asyncio.gather(*late, return_exceptions=True)

    secret = config.webhook_secret.get_secret_value() if config.webhook_secret else None
    url = config.webhook_url.rstrip("/") + config.webhook_path  # type: ignore[union-attr]
    allowed_updates = dp.resolve_used_update_types()
    await persistently(lambda: bot.set_webhook(url, secret_token=secret, allowed_updates=allowed_updates, drop_pending_updates=False))
    app = web.Application()
    RequestHandler(dispatcher=dp, bot=bot, secret_token=secret).register(app, path=config.webhook_path)
    setup_application(app, dp, bot=bot)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, config.webhook_host, config.webhook_port)
    await site.start()
    logger.info("webhook listening on %s:%s%s", config.webhook_host, config.webhook_port, config.webhook_path)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)
    try:
        await stop.wait()
    finally:
        await runner.cleanup()


def main() -> None:
    config = get_settings()
    setup_logging(config.log_level, config.log_dir, config.secret_values())
    config.storage_dir.mkdir(parents=True, exist_ok=True)
    if config.auto_migrate:
        run_migrations(config)
    with suppress(KeyboardInterrupt):
        asyncio.run(run(config))


if __name__ == "__main__":
    main()
