"""Path safety, secrets in the logs, translations parity. Isolation between users: test_forged_buttons.py and test_archive.py."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.config import ConfigError, load_settings
from app.i18n.en import STRINGS as EN
from app.i18n.ru import STRINGS as RU
from app.utils.logging import setup_logging
from tests.conftest import App


def test_translations_have_the_same_keys() -> None:
    assert set(RU) == set(EN)


async def test_stored_media_paths_cannot_escape_media_dir(app: App) -> None:
    store = app.services.store
    assert store.absolute("../../etc/passwd") is None
    assert store.absolute("media/../../outside.txt") is None
    assert store.absolute("media/1/2/file.jpg") is not None


GOOGLE_KEY = "AIza" + "Sy" + "x1_-" * 9
TOKEN = "4242424242:" + "AAF-token_of_a_test_bot_0123456789"


@pytest.fixture
def log_text(tmp_path: Path) -> Iterator[Callable[[], str]]:
    """The real logging set-up of the bot, with a file of its own. Returns everything written so far."""
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    setup_logging("DEBUG", tmp_path, ["my-webhook-secret"])
    yield lambda: (tmp_path / "ghostbox.log").read_text(encoding="utf-8")
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    for handler in before:
        root.addHandler(handler)
    root.setLevel(level)


def test_no_secret_gets_into_the_log(log_text: Callable[[], str]) -> None:
    log = logging.getLogger("test")
    secrets = {
        "token": TOKEN,
        "google": GOOGLE_KEY,
        "anthropic": "sk-ant-" + "api03-" + "abcdef0123456789",
        "openai": "sk-" + "proj_0123456789abcdef",
        "configured": "my-webhook-secret",
        "database": "p4ss%40word",
    }
    log.info("getMe https://api.telegram.org/bot%s/getMe", secrets["token"])
    log.info("key=%s", secrets["google"])
    log.warning("headers: {'x-api-key': '%s', 'Authorization': 'Bearer %s'}", secrets["anthropic"], secrets["openai"])
    log.error("webhook %s", secrets["configured"])
    log.error("cannot connect to postgresql+asyncpg://ghostbox:%s@db:5432/ghostbox", secrets["database"])
    try:
        raise RuntimeError(f"bot{secrets['token']} failed")
    except RuntimeError:
        log.exception("crash with %s", secrets["google"])
    log.info("a mistake in the call: %d %s", secrets["token"])
    log.handle(logging.makeLogRecord({"msg": "where", "levelno": logging.INFO, "stack_info": f"Stack:\n  get({secrets['token']!r})"}))
    written = log_text()
    for name, secret in secrets.items():
        assert secret not in written, name
    assert "RuntimeError" in written and "ghostbox:***@db:5432/ghostbox" in written, "the rest of the message stays readable"
    assert "a mistake in the call" in written and "get('***')" in written


def test_passwords_of_the_database_and_redis_are_secrets_too() -> None:
    config = load_settings(
        bot_token=TOKEN,
        ai_provider="gemini",
        ai_api_key=GOOGLE_KEY,
        ai_model="gemini-3.5-flash-lite",
        encryption_key=Fernet.generate_key().decode(),
        database_url="postgresql+asyncpg://ghostbox:p4ss%40word@db:5432/ghostbox",
        redis_url="redis://:redis-pass@cache:6379/0",
    )
    assert {TOKEN, GOOGLE_KEY, "p4ss%40word", "p4ss@word", "redis-pass"} <= set(config.secret_values())
    shown = f"{config!r} {config}"
    assert TOKEN not in shown and GOOGLE_KEY not in shown


def test_a_wrong_setting_is_named_without_its_value() -> None:
    with pytest.raises(ConfigError) as error:
        load_settings(bot_token="broken-token-value", ai_provider="gemini", ai_api_key=GOOGLE_KEY, ai_timeout="soon-please")
    text = str(error.value)
    assert "BOT_TOKEN" in text and "AI_TIMEOUT" in text
    assert "broken-token-value" not in text and GOOGLE_KEY not in text
