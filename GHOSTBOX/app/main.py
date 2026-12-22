"""Application entry point: build everything, then run long polling or a webhook server."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import signal
from contextlib import suppress

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, BotCommandScopeAllPrivateChats, BotFullInfo
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app import __version__
from app.commands.implementations import build_registry
from app.config import BASE_DIR, Settings, get_settings
from app.container import Services, build_services
from app.database.database import Database
from app.i18n import t
from app.middlewares.context import AccessMiddleware, ChannelMiddleware, ThrottleMiddleware, UserContextMiddleware
from app.services.sokrat_service import load_styles
from app.utils.logging import setup_logging

logger = logging.getLogger("ghostbox")

BOT_COMMANDS = ("start", "menu", "pro", "help", "settings", "stop", "cancel")


# ---------------------------------------------------------------------- migrations
def run_migrations(config: Settings) -> None:
    """`alembic upgrade head` (runs before the event loop starts: env.py uses asyncio.run)."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", config.database_url.replace("%", "%%"))
    cfg.attributes["skip_logging"] = True  # keep the app's own logging handlers
    command.upgrade(cfg, "head")


# ---------------------------------------------------------------------- wiring
def build_storage(config: Settings) -> BaseStorage:
    if config.redis_url:
        from aiogram.fsm.storage.redis import RedisStorage

        return RedisStorage.from_url(config.redis_url)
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
        groups.router,
        private.router,
    )


async def set_commands(bot: Bot) -> None:
    for lang in ("ru", "en"):
        commands = [BotCommand(command=name, description=t(lang, f"botcmd.{name}")) for name in BOT_COMMANDS]
        await bot.set_my_commands(commands, scope=BotCommandScopeAllPrivateChats(), language_code=None if lang == "ru" else lang)


async def restore_state(services: Services) -> None:
    resumed = await services.tasks.restore({"spam": services.spam.resume, "print": services.typing.resume})
    services.store.start_workers()
    requeued = await services.store.requeue_pending()
    removed = await services.archive.purge_tmp()
    logger.info("restored tasks=%s media_requeued=%s tmp_removed=%s", resumed, requeued, removed)


def build_scheduler(services: Services) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")
    lang = services.config.default_language
    scheduler.add_job(services.moderation.process_expired, "interval", seconds=30, args=[lang], id="unmute", max_instances=1, coalesce=True)
    scheduler.add_job(services.retention.run, "interval", hours=1, id="retention", max_instances=1, coalesce=True)
    scheduler.add_job(services.ghost.process_vanish, "interval", seconds=15, id="vanish", max_instances=1, coalesce=True)
    scheduler.add_job(services.maintenance.check_disk, "interval", minutes=10, id="disk", max_instances=1, coalesce=True)
    scheduler.add_job(services.maintenance.backup, "cron", hour=2, minute=17, id="backup", max_instances=1, coalesce=True)
    scheduler.add_job(services.pro.remind, "interval", minutes=30, args=[services.bot], id="pro_remind", max_instances=1, coalesce=True)
    return scheduler


def build_bot(config: Settings) -> Bot:
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")  # aiohttp ignores it by default
    kwargs: dict[str, object] = {"proxy": proxy} if proxy else {}
    if config.telegram_api_server:
        kwargs["api"] = TelegramAPIServer.from_base(config.telegram_api_server, is_local=True)
    session = AiohttpSession(**kwargs) if kwargs else None  # type: ignore[arg-type]
    return Bot(
        token=config.bot_token.get_secret_value(),
        session=session,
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
    registry = build_registry(config, len(load_styles()))
    services = build_services(config, db, bot, registry)
    storage = build_storage(config)
    dp = build_dispatcher(services, storage)

    me = await bot.get_me()
    services.banners.bot_username = me.username or ""
    services.growth.bot_username = me.username or ""
    logger.info("GHOSTBOX %s started as @%s (id %s)", __version__, me.username, me.id)
    await check_bot_settings(config, bot, me)
    await set_commands(bot)
    await restore_state(services)
    scheduler = build_scheduler(services)
    scheduler.start()
    disk = shutil.disk_usage(config.storage_dir)
    logger.info("disk used: %.0f%% (%d of %d MB)", services.maintenance.disk_percent(), disk.used >> 20, disk.total >> 20)

    allowed_updates = dp.resolve_used_update_types()
    try:
        if config.webhook_url:
            await run_webhook(config, bot, dp, allowed_updates)
        else:
            await bot.delete_webhook(drop_pending_updates=False)
            await dp.start_polling(bot, allowed_updates=allowed_updates, handle_signals=True)
    finally:
        scheduler.shutdown(wait=False)
        await services.close()
        await storage.close()
        await bot.session.close()
        await db.dispose()
        logger.info("GHOSTBOX stopped")


async def run_webhook(config: Settings, bot: Bot, dp: Dispatcher, allowed_updates: list[str]) -> None:
    from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
    from aiohttp import web

    secret = config.webhook_secret.get_secret_value() if config.webhook_secret else None
    url = config.webhook_url.rstrip("/") + config.webhook_path  # type: ignore[union-attr]
    await bot.set_webhook(url, secret_token=secret, allowed_updates=allowed_updates, drop_pending_updates=False)
    app = web.Application()
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=secret).register(app, path=config.webhook_path)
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
