"""README.md and .env.example say what the code really does."""

from __future__ import annotations

import re
from pathlib import Path

from app.commands.implementations import build_registry
from app.config import Settings, load_settings

BOT_TOKEN = "4242424242:TEST-TOKEN-FOR-GHOSTBOX-INTEGRATION-OK"
ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = (ROOT / ".env.example").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")


def test_the_example_lists_every_setting_with_its_default(tmp_path: Path) -> None:
    listed = set(re.findall(r"^(?:# )?([A-Z][A-Z0-9_]+)=", EXAMPLE, re.MULTILINE))
    assert listed - {"POSTGRES_PASSWORD"} == {name.upper() for name in Settings.model_fields}

    env = tmp_path / ".env"
    env.write_text(EXAMPLE.replace("BOT_TOKEN=\n", f"BOT_TOKEN={BOT_TOKEN}\n"), encoding="utf-8")
    copied, untouched = Settings(_env_file=env), Settings(_env_file=None, bot_token=BOT_TOKEN)  # type: ignore[call-arg]
    different = {name for name in Settings.model_fields if getattr(copied, name) != getattr(untouched, name)}
    assert different == set(), "a copy of the example must behave like no settings at all"


def test_the_readme_names_every_command() -> None:
    registry = build_registry(load_settings(bot_token=BOT_TOKEN))
    missing = [spec.name for spec in registry.commands() if f"`.{spec.name}" not in README]
    assert missing == []


def test_the_readme_names_only_files_and_variables_that_exist() -> None:
    known = {name.upper() for name in Settings.model_fields} | {"TEST_DATABASE_URL", "RAILWAY_RUN_UID", "POSTGRES_PASSWORD"}
    known |= {"RAILWAY_DEPLOYMENT_DRAINING_SECONDS"}
    assert set(re.findall(r"`([A-Z][A-Z0-9]*_[A-Z0-9_]+)(?:=[^`]*)?`", README)) <= known
    for path in re.findall(r"`((?:app|tests|docs|migrations)/[\w/.-]+)`", README + (ROOT / "docs/PROGRESS.md").read_text(encoding="utf-8")):
        assert (ROOT / path).exists(), path
