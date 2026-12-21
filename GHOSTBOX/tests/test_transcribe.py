""".text: a voice message turned into text by an AI that accepts audio."""

from __future__ import annotations

import io
import shutil
import subprocess

import pytest
from aiogram import Bot
from aiogram.types import Voice
from cryptography.fernet import Fernet

from tests.conftest import App
from tests.test_ai import FakeFactory
from tests.test_business import connect, dm_texts


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {
        "ai_provider": "gemini",
        "ai_api_key": "gemini-test-key-0123456789",
        "ai_model": "gemini-3.5-flash-lite",
        "ai_allowed_providers": ["gemini"],
        "encryption_key": Fernet.generate_key().decode(),
    }


def _voice_bytes() -> bytes:
    assert shutil.which("ffmpeg"), "ffmpeg is needed for .text"
    command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=250:duration=2", "-c:a", "libopus", "-f", "ogg", "pipe:1"]
    return subprocess.run(command, capture_output=True, check=True).stdout


async def test_text_transcribes_a_voice_message_into_the_owner_dm(app: App, monkeypatch) -> None:
    factory = FakeFactory()
    app.services.ai.factory = factory  # type: ignore[assignment]
    ogg = _voice_bytes()
    downloaded: list[str] = []

    async def fake_download(self, file, destination=None, **kwargs):  # type: ignore[no-untyped-def]
        downloaded.append(file)
        return io.BytesIO(ogg)

    monkeypatch.setattr(Bot, "download", fake_download)
    await connect(app)
    partner = app.partner_in_business_chat()
    await partner.send(None, fields={"voice": Voice(file_id="voice-77", file_unique_id="v77", duration=2)})
    await app.owner_in_business_chat().reply(partner.chat.messages[-1], ".text")

    assert downloaded == ["voice-77"]
    content = factory.provider.requests[-1].messages[-1]["content"]
    audio = next(part for part in content if part["type"] == "input_audio")["input_audio"]
    assert audio["format"] == "wav" and audio["data"].startswith("UklGR"), "a real WAV file is sent"
    last = dm_texts(app)[-1]
    assert "Расшифровка" in last and "Ответ от ИИ" in last


async def test_text_needs_a_reply_to_audio(app: App) -> None:
    await connect(app)
    await app.owner.send(".text")
    assert "Ответь командой" in dm_texts(app)[-1]
