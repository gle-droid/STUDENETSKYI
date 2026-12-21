""".sound: meme sounds as voice messages, added from voice replies or Myinstants links."""

from __future__ import annotations

import shutil
import subprocess

import httpx
from aiogram.methods import SendVoice
from aiogram.types import Voice

from app.services.sound_service import SoundService
from tests.conftest import CONNECTION_ID, OWNER_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts


async def test_add_from_a_voice_reply_then_play_list_delete(app: App) -> None:
    await connect(app)
    partner = app.partner_in_business_chat()
    owner = app.owner_in_business_chat()
    await partner.send(None, fields={"voice": Voice(file_id="voice-1", file_unique_id="vu1", duration=2)})
    await owner.reply(partner.chat.messages[-1], ".sound add бу")
    assert "добавлен" in dm_texts(app)[-1]

    await owner.send(".sound бу")
    sent = app.env.calls.last(SendVoice)
    assert sent.chat_id == PARTNER_ID and sent.voice == "voice-1" and sent.business_connection_id == CONNECTION_ID

    await app.owner.send(".sound")
    assert "бу" in dm_texts(app)[-1]
    await app.owner.send(".sound del бу")
    assert "удалён" in dm_texts(app)[-1]
    await app.owner.send(".sound бу")
    assert "нет звуков" in dm_texts(app)[-1]


async def test_only_myinstants_links_are_downloaded(app: App) -> None:
    await connect(app)
    await app.owner.send(".sound add x https://example.com/a.mp3")
    assert "myinstants.com" in dm_texts(app)[-1]


def _tone_mp3() -> bytes:
    assert shutil.which("ffmpeg"), "ffmpeg is needed to convert sounds"
    command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=200:duration=1", "-f", "mp3", "pipe:1"]
    return subprocess.run(command, capture_output=True, check=True).stdout


async def test_add_from_a_myinstants_link_converts_to_voice(app: App) -> None:
    mp3 = _tone_mp3()
    page = b"<html><button onclick=\"play('/media/sounds/fart.mp3', 'loader', 'fart')\"></button></html>"
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.path.endswith(".mp3"):
            return httpx.Response(200, content=mp3)
        return httpx.Response(200, content=page)

    await app.services.sound.close()
    app.services.sound = SoundService(app.services.bot, app.services.settings, transport=httpx.MockTransport(handler))
    await app.owner.send(".sound add пук https://www.myinstants.com/ru/instant/fart-12345/")
    assert requested == ["https://www.myinstants.com/ru/instant/fart-12345/", "https://www.myinstants.com/media/sounds/fart.mp3"]
    upload = app.env.calls.last(SendVoice)
    assert upload.chat_id == OWNER_ID and "добавлен" in (upload.caption or "")
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    prefs = await app.services.settings.prefs(owner.id)
    assert "пук" in app.services.sound.sounds(prefs)
